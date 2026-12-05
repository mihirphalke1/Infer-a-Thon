"""Capture the four catalog reranks from a running local SIE process."""

import argparse
from datetime import datetime, timezone
import http.client
import json
import os
from tempfile import NamedTemporaryFile
from time import perf_counter

from landmark import ranking


def capture(base_url):
    openapi, _ = ranking.request_json(base_url, "/openapi.json", timeout=30)
    info = openapi["info"]
    if info["title"] != "SIE Server" or info["version"] != ranking.SIE_RELEASE:
        raise ValueError(f"expected the official SIE Server version {ranking.SIE_RELEASE}")
    model_info, _ = ranking.request_json(base_url, f"/v1/models/{ranking.MODEL}")
    if model_info["name"] != ranking.MODEL or model_info["revision"] != ranking.MODEL_REVISION:
        raise ValueError("SIE did not report the pinned model revision")

    entries = {}
    cases = json.loads((ranking.ROOT / "cases" / "catalog.json").read_text(encoding="utf-8"))
    ids = ranking.candidate_ids()
    for case in cases:
        request = ranking.rerank_request(case["report"])
        started = perf_counter()
        response, headers = ranking.request_json(base_url, ranking.RERANK_PATH, request, timeout=30)
        elapsed_ms = round((perf_counter() - started) * 1000, 2)
        results = ranking.response_rankings(response)
        if headers.get("x-sie-served-by") != "local":
            raise ValueError("SIE did not confirm a locally served rerank")

        entries[ranking.request_key(request, ids)] = {
            "caseId": case["id"],
            "candidateIds": ids,
            "request": request,
            "response": response,
            "servedBy": headers["x-sie-served-by"],
            "elapsedMs": elapsed_ms,
        }
        print(f'{case["id"]}  {results[0]["id"]}  {results[0]["score"]:.6f}  {elapsed_ms:.2f} ms')

    return {
        "schemaVersion": 1,
        "provenance": {
            "engine": "Superlinked SIE",
            "serverVersion": info["version"],
            "model": model_info["name"],
            "modelRevision": model_info["revision"],
            "profileIdentity": model_info["profiles"]["default"]["identity"],
            "path": ranking.RERANK_PATH,
            "capturedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        "entries": entries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=os.getenv(ranking.SIE_ENV, "http://127.0.0.1:8080"))
    args = parser.parse_args()
    try:
        recording = capture(args.url)
        path = ranking.RECORDING_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
            json.dump(recording, temp, ensure_ascii=False, indent=2, allow_nan=False)
            temp.write("\n")
        os.replace(temp.name, path)
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, OverflowError) as exc:
        parser.exit(1, f"Could not capture SIE reranks: {exc}\n")


if __name__ == "__main__":
    main()
