"""Snapshot merged twbs/bootstrap accessibility pull requests and the issues they close.

Uses the GitHub GraphQL API through an authenticated `gh` CLI. Only public data is read.
The snapshot is the precedent corpus that Landmark searches with SIE, and the
issue-to-PR links recorded by GitHub are the ground truth for the retrieval benchmark.
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "evidence" / "history" / "bootstrap-a11y.json"
REPO = "twbs/bootstrap"
SEARCHES = [
    f"repo:{REPO} is:pr is:merged label:accessibility",
    f"repo:{REPO} is:pr is:merged a11y in:title",
    f"repo:{REPO} is:pr is:merged aria in:title",
]
QUERY = """
query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 50, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        number title body url mergedAt
        labels(first: 10) { nodes { name } }
        closingIssuesReferences(first: 5) {
          nodes { number title body url repository { nameWithOwner } }
        }
      }
    }
  }
}
"""
MAX_TEXT = 1200


def clean(text):
    """Drop markup, links, issue numbers and templates so retrieval sees the description only."""
    text = re.sub(r"<!--.*?-->", " ", text or "", flags=re.S)
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"(?i)\b(close[sd]?|fix(e[sd])?|resolve[sd]?|ref(s)?)\b:?\s*#\d+", " ", text)
    text = re.sub(r"#\d+", " ", text)
    text = re.sub(r"[#>*_`|]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:MAX_TEXT]


def search(query):
    after = None
    while True:
        args = ["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"q={query}"]
        if after:
            args += ["-f", f"after={after}"]
        data = json.loads(subprocess.run(args, check=True, capture_output=True, text=True).stdout)
        page = data["data"]["search"]
        yield from (node for node in page["nodes"] if node)
        if not page["pageInfo"]["hasNextPage"]:
            return
        after = page["pageInfo"]["endCursor"]


def snapshot(extra_prs):
    prs = {}
    for query in SEARCHES:
        for node in search(query):
            prs.setdefault(node["number"], node)
    for number in extra_prs:
        if number not in prs:
            for node in search(f"repo:{REPO} is:pr is:merged {number}"):
                if node["number"] == number:
                    prs[number] = node

    corpus, queries = [], []
    for number in sorted(prs):
        node = prs[number]
        corpus.append({
            "pr": number,
            "title": node["title"],
            "text": clean(node["body"]),
            "url": node["url"],
            "mergedAt": node["mergedAt"],
            "labels": sorted(label["name"] for label in node["labels"]["nodes"]),
        })
        for issue in node["closingIssuesReferences"]["nodes"]:
            if issue["repository"]["nameWithOwner"] != REPO:
                continue
            queries.append({
                "issue": issue["number"],
                "title": issue["title"],
                "text": clean(issue["body"]),
                "url": issue["url"],
                "fixedBy": number,
            })
    seen, unique = set(), []
    for item in queries:
        if item["issue"] not in seen:
            seen.add(item["issue"])
            unique.append(item)
    return {
        "schemaVersion": 1,
        "source": f"GitHub GraphQL search over {REPO}",
        "searches": SEARCHES,
        "capturedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "groundTruth": "GitHub closingIssuesReferences: the issues each merged pull request closed",
        "cleaning": "Comments, code blocks, links, URLs and #numbers removed; text truncated to "
                    f"{MAX_TEXT} characters",
        "corpus": corpus,
        "queries": unique,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    catalog = json.loads((ROOT / "cases" / "catalog.json").read_text(encoding="utf-8"))
    data = snapshot([case["pr"] for case in catalog if case.get("pr")])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f'{len(data["corpus"])} pull requests, {len(data["queries"])} linked issues -> {args.output}')


if __name__ == "__main__":
    main()
