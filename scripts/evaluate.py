"""Compare retrieval on eight authored reports, separate from the historical demo inputs."""

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from landmark import ranking  # noqa: E402 (support direct script invocation)


def words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def overlap(query, document):
    left, right = words(query), words(document)
    return len(left & right) / len(left | right)


def evaluate():
    records = json.loads((ROOT / "evaluation/reports.json").read_text())
    observed = []
    for item in records:
        report = item["report"]
        baseline = max(ranking.PLAYBOOKS, key=lambda book: overlap(report, book["text"]))
        result = ranking.rank(report)
        if result["mode"] != "live" or not result["rankings"]:
            raise SystemExit("Evaluation requires a running SIE endpoint in LANDMARK_SIE_URL.")
        observed.append({**item, "lexical": baseline["id"], "sie": result["rankings"][0]["id"],
                         "rankings": result["rankings"]})
    return {"measure": "top-1 repair playbook on eight hand-authored report paraphrases",
            "model": ranking.MODEL, "modelRevision": ranking.MODEL_REVISION,
            "baseline": "Jaccard similarity of lowercase alphanumeric word sets; catalog order breaks ties",
            "count": len(observed),
            "lexicalCorrect": sum(r["lexical"] == r["expected"] for r in observed),
            "sieCorrect": sum(r["sie"] == r["expected"] for r in observed),
            "scope": "Four known repair families. Synthetic reports; no independent production sample.",
            "reports": observed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = json.dumps(evaluate(), indent=2) + "\n"
    if args.output:
        args.output.write_text(output)
    else:
        print(output, end="")
