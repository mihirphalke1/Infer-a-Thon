"""Embed the precedent corpus with SIE and record exact replays for the catalog reports.

Requires a live SIE deployment: LANDMARK_SIE_URL (self-hosted) or SIE_API_KEY (Serverless).
"""

import argparse
from datetime import datetime, timezone
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from landmark import history, sie  # noqa: E402

BATCH = 16


def model_revision(model, deployment):
    try:
        info, _ = sie.call(f"/v1/models/{model}", deployment=deployment)
        return info.get("revision")
    except sie.SIEError:
        return None  # SIE Serverless does not expose per-model details


def build_index(deployment, model):
    documents = history.corpus()
    vectors, served = [], set()
    for start in range(0, len(documents), BATCH):
        batch = [history.document_text(pr) for pr in documents[start:start + BATCH]]
        encoded, headers = sie.encode(model, batch, is_query=False, deployment=deployment)
        vectors.extend(encoded)
        served.add(headers.get("x-sie-served-by") or deployment["kind"])
        print(f"embedded {len(vectors)}/{len(documents)}", file=sys.stderr)
    index = {
        "schemaVersion": 1,
        "engine": "Superlinked SIE",
        "deployment": deployment["kind"],
        "servedBy": sorted(served),
        "model": model,
        "modelRevision": model_revision(model, deployment),
        "dim": len(vectors[0]),
        "corpusSha256": history.corpus_digest(documents),
        "prs": [pr["pr"] for pr in documents],
        "capturedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "vectors": history.pack(vectors),
    }
    history.index_path(model).write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")


def record(deployment, reports):
    documents, vectors, _ = history.load_index()
    entries = {}
    for case_id, report in reports:
        query = history.query_text(report.strip())
        results, raw = history.live_search(query, documents, vectors, deployment)
        entries[history.recording_key(query)] = {"caseId": case_id, "query": query, **raw}
        top = results[0]
        print(f'{case_id:<12} -> #{top["pr"]} {top["title"][:60]}  ({top["similarity"]:.3f})')
    data = {
        "schemaVersion": 1,
        "engine": "Superlinked SIE",
        "deployment": deployment["kind"],
        "embedModel": history.EMBED_MODEL,
        "embedModelRevision": model_revision(history.EMBED_MODEL, deployment),
        "capturedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "entries": entries,
    }
    history.RECORDING_PATH.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-index", action="store_true", help="reuse the existing corpus index")
    parser.add_argument("--index-only", action="store_true", help="build the index, skip recordings")
    args = parser.parse_args()
    deployment = sie.target()
    if deployment is None:
        parser.exit(1, "Set LANDMARK_SIE_URL or SIE_API_KEY to reach a live SIE deployment.\n")
    model = history.embed_model_for(deployment)
    if not args.skip_index:
        build_index(deployment, model)
    if args.index_only:
        return
    if deployment["kind"] != "local":
        parser.exit(1, "Recordings replay the self-hosted model; record them with LANDMARK_SIE_URL.\n")
    catalog = json.loads((ROOT / "cases" / "catalog.json").read_text(encoding="utf-8"))
    extra = json.loads((ROOT / "evaluation" / "reports.json").read_text(encoding="utf-8"))
    reports = [(case["id"], case["report"]) for case in catalog]
    reports += [(f'eval-{n}', item["report"]) for n, item in enumerate(extra)]
    record(deployment, reports)


if __name__ == "__main__":
    main()
