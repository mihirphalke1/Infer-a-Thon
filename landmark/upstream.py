"""Audit a verified edit against the fix Bootstrap's maintainers merged.

The merged diffs are never shown to ranking, repair or verification. The audit
runs only after a fresh browser has verified the approved edit, so it can
confirm the agent's work but cannot shape it.
"""

import json
from pathlib import Path


UPSTREAM = Path(__file__).resolve().parents[1] / "cases" / "upstream.json"


def load(path=UPSTREAM):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def changed_lines(diff):
    """Return the lines a diff adds and removes, ignoring indentation-only changes."""
    added, removed = [], []
    for line in diff.splitlines():
        if line.startswith(("+++", "---")):
            continue
        if line.startswith("+"):
            added.append(line[1:].strip())
        elif line.startswith("-"):
            removed.append(line[1:].strip())
    whitespace_only = set(added) & set(removed)
    return ([line for line in dict.fromkeys(added) if line and line not in whitespace_only],
            [line for line in dict.fromkeys(removed) if line and line not in whitespace_only])


def audit(case_id, diff, upstream=None):
    """Compare a verified diff with the merged upstream change for the same case."""
    upstream = load() if upstream is None else upstream
    entry = upstream.get(case_id)
    if not entry or not diff:
        return None
    ours_added, ours_removed = changed_lines(diff)
    theirs_added, theirs_removed = changed_lines(entry["diff"])
    matched = [line for line in ours_added if line in theirs_added]
    removed = [line for line in ours_removed if line in theirs_removed]
    total = len(ours_added) + len(ours_removed)
    matched_count = len(matched) + len(removed)
    return {
        "pr": entry["pr"],
        "url": entry["url"],
        "path": entry["path"],
        "diff": entry["diff"],
        "matched": matched_count,
        "total": total,
        "identical": bool(total) and matched_count == total,
        "matchedLines": matched,
    }
