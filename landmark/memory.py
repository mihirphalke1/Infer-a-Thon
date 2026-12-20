"""Fix memory: name the same thing the same way every time.

When a person accepts a name for an element ("Close" for an icon button, "Search products"
for a field), Landmark remembers it together with what the element looked like. The next
time the same element, or one very like it, turns up without a name (on another page, or
after a redesign), the suggestion is the name the team already chose, and it says where
that came from. Consistent names matter: a screen reader user who learned "Close" on one
page shouldn't meet "Dismiss" on the next.

Matching is exact first (the same tag, classes and attributes, ignoring ids and numbers),
then, with Superlinked SIE, by meaning: the element is embedded and compared with the
remembered ones.
"""

import json
import math
import re
import threading
import time
from pathlib import Path

from . import sie

EMBEDDER = "Snowflake/snowflake-arctic-embed-l-v2.0"
SIMILAR = 0.9  # cosine; below this, two elements are too different to share a name
LIMIT = 2000
# Names that must differ from one element to the next: links that need telling apart, and pictures,
# which look alike once their file is left out. Sharing a remembered name would bring the problem back.
_OWN_NAME = {"samelink", "image", "truth-image"}


def signature(finding):
    """What an element looks like, without what changes between builds and pages."""
    where = finding.get("where") or ""
    where = re.sub(r'\s(id|style|data-[\w-]+|href|src|srcset|value|tabindex)="[^"]*"', "", where)
    where = re.sub(r"\d+", "#", where)
    return f"{finding['kind']} {' '.join(where.split())}"


def _cosine(first, second):
    dot = sum(a * b for a, b in zip(first, second))
    return dot / ((math.sqrt(sum(a * a for a in first)) * math.sqrt(sum(b * b for b in second))) or 1)


class Memory:
    def __init__(self, directory):
        self.path = Path(directory) / "memory.json"
        self.lock = threading.Lock()

    def _load(self):
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return []

    def remember(self, findings, choices, page):
        """Keep the names a person accepted. Returns how many were new or changed."""
        by_key = {finding["key"]: finding for finding in findings}
        with self.lock:
            entries = self._load()
            known = {(entry["signature"], entry["attribute"]): entry for entry in entries}
            changed = 0
            # Elements that look the same but were given different names can't share one.
            given = {}
            for key, value in choices.items():
                if key in by_key:
                    given.setdefault(signature(by_key[key]), set()).add(value)
            for key, value in choices.items():
                finding = by_key.get(key)
                suggestion = (finding or {}).get("suggestion") or {}
                if not finding or not suggestion.get("attribute") or finding["kind"] in _OWN_NAME \
                        or len(given[signature(finding)]) > 1:
                    continue
                entry = {"signature": signature(finding), "kind": finding["kind"], "attribute": suggestion["attribute"],
                         "value": value, "page": page, "at": time.time()}
                old = known.get((entry["signature"], entry["attribute"]))
                if old and old["value"] == value:
                    continue
                if old:
                    entries.remove(old)
                entries.append(entry)
                changed += 1
            if changed:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(entries[-LIMIT:], indent=1))
        return changed

    def recall(self, findings, *, use_sie=True):
        """Put remembered names on the findings they fit. Returns how many were used, and how they matched."""
        entries = self._load()
        if not entries:
            return 0, None
        open_findings = [finding for finding in findings if (finding.get("suggestion") or {}).get("canApply")
                         and finding["kind"] not in _OWN_NAME]
        # Elements that look alike but were already given different names here (one per product card) keep them.
        offered = {}
        for finding in open_findings:
            offered.setdefault(signature(finding), set()).add(finding["suggestion"].get("value"))
        open_findings = [finding for finding in open_findings if len(offered[signature(finding)]) == 1]
        exact = {(entry["signature"], entry["attribute"]): entry for entry in entries}
        used, matched = 0, {"same": 0, "similar": 0}
        waiting = []
        for finding in open_findings:
            entry = exact.get((signature(finding), finding["suggestion"]["attribute"]))
            if entry:
                used += _apply(finding, entry, "the same element")
                matched["same"] += 1
            else:
                waiting.append(finding)
        if waiting and use_sie and sie.target() is not None:
            try:
                texts = [signature(finding) for finding in waiting] + [entry["signature"] for entry in entries]
                vectors = []
                for start in range(0, len(texts), 64):
                    vectors += sie.encode(EMBEDDER, texts[start:start + 64], is_query=False)[0]
                mine, theirs = vectors[:len(waiting)], vectors[len(waiting):]
                for finding, vector in zip(waiting, mine):
                    scored = [(_cosine(vector, other), entry) for other, entry in zip(theirs, entries)
                              if entry["kind"] == finding["kind"] and entry["attribute"] == finding["suggestion"]["attribute"]]
                    best = max(scored, key=lambda pair: pair[0], default=None)
                    if best and best[0] >= SIMILAR:
                        used += _apply(finding, best[1], "a very similar element")
                        matched["similar"] += 1
            except (sie.SIEError, KeyError, TypeError, ValueError):
                pass
        return used, matched


def _apply(finding, entry, how):
    from .suggest import clean_choice

    suggestion = finding["suggestion"]
    if clean_choice(suggestion, entry["value"]) is None:
        return 0
    finding["remembered"] = {"value": entry["value"], "page": entry["page"], "how": how}
    suggestion.update(value=entry["value"], check=False,
                      basis=f"the name your team chose for {how} on {entry['page']}",
                      summary=f"Use “{entry['value']}”, as on {entry['page']}.")
    return 1
