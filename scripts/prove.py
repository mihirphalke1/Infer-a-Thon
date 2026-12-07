"""Exercise the HTTP workflow and compare its verified edits to merged upstream changes."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

CATALOG = Path(__file__).resolve().parents[1] / "cases/catalog.json"
# Accepted lines from the upstream diffs; excluded from the agent's playbooks and tools.
ACCEPTED = {
    "checkout": ['<h1 class="h2">Checkout form</h1>'],
    "pagination": ['<li class="page-item active">', '<a class="page-link" href="#" aria-current="page">2</a>'],
    "navigation": ['<a class="nav-link nav-item disabled" role="tab" href="#" aria-disabled="true">Disabled</a>'],
}


def local_client(port):
    origin = f"http://127.0.0.1:{port}"

    def fetch(path, body=None, raw=False):
        req = Request(origin + path, data=None if body is None else json.dumps(body).encode(),
                      headers={"Origin": origin, "Content-Type": "application/json"})
        with urlopen(req, timeout=60) as response:
            data = response.read()
        return data if raw else json.loads(data)

    return fetch


def run_proof(fetch, require_live):
    results = []
    for case in json.loads(CATALOG.read_text()):
        run = fetch("/api/runs", {"caseId": case["id"]})
        if require_live and run["engine"] not in {"live", "serverless"}:
            raise ValueError(f"{case['id']}: expected live inference, got {run['engine']}")
        observed = {"source": {"pullRequest": case["url"], "revision": case["sourceRevision"],
                               "path": case["sourcePath"]}, "caseId": case["id"]}
        if case["id"] in ACCEPTED:
            if run["status"] != "proposed" or not any(not c["passed"] for c in run["before"]):
                raise ValueError(f"Expected a reproduced, reviewable issue: {case['id']}, {run['decision']}")
            run = fetch(f"/api/runs/{run['id']}/approve", {"digest": run["digest"]})
            if run["status"] != "verified" or not run["after"] or not all(c["passed"] for c in run["after"]):
                raise ValueError(f"{case['id']}: verification failed: {run['after']}")
            html = fetch(f"/api/runs/{run['id']}/source", raw=True)
            if not all(line.encode() in html for line in ACCEPTED[case["id"]]):
                raise ValueError(f"{case['id']}: downloaded source differs from upstream target")
            observed.update(approvedSha256=hashlib.sha256(html).hexdigest(), matchesAcceptedEdit=True)
        elif run["status"] != "blocked" or run["digest"] or run["diff"]:
            raise ValueError("The ambiguity challenge yielded a patch")
        receipt = fetch(f"/api/runs/{run['id']}/proof")
        if receipt != run:
            raise ValueError("Exported receipt differs from API result")
        results.append({**observed, "receipt": receipt})
    return results


def check_import(fetch):
    payload = {
        "filename": "statements.html", "title": "Statement archive pagination",
        "report": "While browsing statements, the focused link for the selected year does not announce that it is the current page.",
        "html": ('<main><nav aria-label="Statement archive"><ul>'
                 '<li><a href="#last">2024</a></li><li class="page-item active" aria-current="page">'
                 '<a href="#selected">2025</a></li><li><a href="#next">2026</a></li></ul></nav></main>'),
    }
    case = fetch("/api/cases", payload)
    run = fetch("/api/runs", {"caseId": case["id"]})
    if run["engine"] not in {"live", "serverless"} or run["status"] != "proposed":
        raise ValueError(f"Live import did not produce the expected proposal: {run['decision']}")
    success = fetch(f"/api/runs/{run['id']}/approve", {"digest": run["digest"]})
    conflicting = fetch("/api/runs", {"caseId": case["id"], "report":
        "The form title is visible, but screen-reader heading navigation finds no level-one heading."})
    if (success["status"] != "verified" or conflicting["engine"] not in {"live", "serverless"}
            or conflicting["status"] != "blocked" or conflicting["diff"]
            or conflicting["rankings"][0]["id"] != "heading"):
        raise ValueError("Expected a verified import and an abstention on conflicting evidence")
    return {"sample": "A synthetic statement archive imported through the same API as Add case.",
            "html": payload["html"], "verified": success, "conflictingReport": conflicting}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=4173)
    parser.add_argument("--require-live", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--import-evidence", type=Path, help="Also check a new import and a conflicting report using live SIE.")
    args = parser.parse_args()
    fetch = local_client(args.port)
    result = run_proof(fetch, args.require_live)
    if args.import_evidence:
        args.import_evidence.write_text(json.dumps(check_import(fetch), indent=2) + "\n")
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + "\n")
    for row in result:
        r = row["receipt"]
        print(f"{row['caseId']:12} {r['status']:9} {r['engine']:9} browser assertions: {len(r['after'])}")
