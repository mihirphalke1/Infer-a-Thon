"""Where to start: which problems block people most, and which few causes produce most problems.

A busy shop page can have 300 problems. Nobody fixes 300 things. Two questions help:

1. Which ones stop someone finishing a task? A nameless "Pay" button matters more than a
   low-contrast footer link. Each problem is placed on a user journey (checkout, sign-in,
   search...) by Superlinked SIE's zero-shot classifier (GLiClass), with plain keyword
   rules as the fallback, then ranked by how badly its kind blocks people.
2. Which problems share a cause? Problems on elements with the same tag, classes and
   kind almost always come from one component or template, so one fix clears them all.
   When the page was built with Landmark's Vite plugin, the source line says it exactly.
"""

from collections import Counter, defaultdict
import re

from . import sie

CLASSIFIER = "knowledgator/gliclass-instruct-large-v1.0"

# How badly each kind of problem stops someone, 3 = they can't go on.
SEVERITY = {
    "label": 3, "button": 3, "link": 3, "trap": 3, "keyboard": 3, "errors": 3, "truth-label": 3, "image": 2,
    "placeholder": 2, "contrast": 2, "focus": 2, "obscured": 2, "samelink": 2, "labelname": 2, "truth-link": 2,
    "truth-image": 2, "reflow": 2, "target": 2, "required": 2, "title": 1, "lang": 1, "langpart": 1, "heading": 1,
    "spacing": 1, "motion": 1, "audio": 2, "current": 1, "disabled": 1, "order": 2, "truth-heading": 1, "animation": 0.5,
}
JOURNEYS = {
    "checkout or payment": ("Checkout", 3), "shopping cart": ("Cart", 3), "sign in or account": ("Sign-in", 3),
    "search": ("Search", 2), "main navigation menu": ("Navigation", 2), "product details": ("Product", 2),
    "page content": ("Content", 1), "footer or legal links": ("Footer", 0.5),
}
_KEYWORDS = [
    ("checkout or payment", r"checkout|payment|pay\b|card-?number|cvv|billing"),
    ("shopping cart", r"cart|basket|\bbag\b|minicart"),
    ("sign in or account", r"log-?in|sign-?in|sign-?up|account|password|register|otp"),
    ("search", r"search|query|\bq\b"),
    ("footer or legal links", r"footer|privacy|terms|cookie|copyright|legal"),
    ("main navigation menu", r"\bnav|menu|header|navbar|drawer|breadcrumb"),
    ("product details", r"product|price|variant|size|colou?r|add-to|quantity|qty"),
]


_MARKUP = {"href", "class", "type", "div", "span", "button", "input", "aria", "label", "labelledby", "role", "tabindex",
           "src", "alt", "img", "http", "https", "www", "com", "data", "style", "name", "value", "true", "false",
           "html", "the", "and", "for", "with", "svg", "path", "title", "text", "link", "item", "wrapper", "container",
           "inner", "outer", "block", "col", "row", "flex", "grid", "hidden", "active", "lm-src"}


def _context(finding):
    """The words that say where a problem is: the element's own tag, classes, address and text.

    The finding's title is left out on purpose: it is the same for every problem of a kind
    ("A target is too small to tap"), so a classifier reading it guesses a journey from our words,
    not the page's.
    """
    where = re.sub(r"\s+", " ", finding.get("where") or "")[:300]
    words = [word for word in re.findall(r"[a-zA-Z]{3,}", where) if word.lower() not in _MARKUP]
    return where if words else ""


def _by_keyword(text):
    if not text:
        return "page content"
    lowered = text.lower()
    for journey, pattern in _KEYWORDS:
        if re.search(pattern, lowered):
            return journey
    return "page content"


def journeys(findings, *, use_sie=True):
    """The journey of each finding, and how it was decided."""
    texts = [_context(finding) for finding in findings]
    labels = [_by_keyword(text) for text in texts]
    # Only elements with words of their own go to the classifier; a bare <button> has no journey to find.
    asked = sorted({text for text in texts if text})
    if use_sie and asked and sie.target() is not None:
        try:
            chosen, calls = {}, 0
            for start in range(0, len(asked), 32):
                chunk = asked[start:start + 32]
                response, _ = sie.call(f"/v1/extract/{CLASSIFIER}", {
                    "items": [{"text": text} for text in chunk], "params": {"labels": list(JOURNEYS)}}, timeout=60)
                calls += 1
                if len(response["items"]) != len(chunk):
                    raise ValueError("SIE answered for a different number of elements")
                for item, text in zip(response["items"], chunk):
                    best = max(item.get("classifications") or [], key=lambda entry: entry["score"], default=None)
                    if best and best["label"] in JOURNEYS and best["score"] >= 0.6:
                        chosen[text] = best["label"]
            return ([chosen.get(text) or label for text, label in zip(texts, labels)],
                    {"method": "sie", "model": CLASSIFIER, "calls": calls, "classified": len(asked)})
        except (sie.SIEError, KeyError, TypeError, ValueError):
            pass
    return labels, {"method": "keywords"}


def _classes(snippet):
    match = re.search(r'class="([^"]*)"', snippet or "")
    tokens = []
    for token in (match[1].split() if match else []):
        # Generated class names (css-1x2y3z, sc-abc123) and numbers change from build to build.
        if re.search(r"\d{2,}|^[a-z]{1,3}-[a-z0-9]{5,}$|^_", token):
            continue
        tokens.append(token)
    return sorted(tokens)[:4]


def _source(snippet):
    match = re.search(r'data-lm-(?:use|src)="([^"]+)"', snippet or "")
    return match[1] if match else None


def causes(findings, minimum=3):
    """Groups of problems that share a cause, biggest first."""
    groups = defaultdict(list)
    for finding in findings:
        snippet = finding.get("where") or ""
        tag = (re.match(r"<([a-zA-Z0-9-]+)", snippet) or [None, ""])[1].lower()
        source = _source(snippet)
        key = (finding["kind"], source) if source else (finding["kind"], tag, tuple(_classes(snippet)))
        # A bare <a> or <button> says nothing about where it came from, so it isn't grouped.
        if not source and not (tag and _classes(snippet)):
            continue
        groups[key].append(finding["key"])
    found = []
    for key, keys in groups.items():
        if len(keys) < minimum:
            continue
        kind = key[0]
        if len(key) == 2:
            label, place = f"the component at {key[1]}", key[1]
        else:
            classes = "." + ".".join(key[2]) if key[2] else ""
            label, place = f"<{key[1]}{' class=' + chr(34) + ' '.join(key[2]) + chr(34) if key[2] else ''}>", f"{key[1]}{classes}"
        found.append({"kind": kind, "count": len(keys), "keys": keys, "pattern": place, "label": label,
                      "traced": len(key) == 2})
    found.sort(key=lambda group: -group["count"])
    return found


def rank(findings, *, use_sie=True, top=5):
    """Fix-first order, with each problem's journey, and the problems grouped by cause."""
    if not findings:
        return None
    placed, method = journeys(findings, use_sie=use_sie)
    scored = []
    for finding, journey in zip(findings, placed):
        name, weight = JOURNEYS[journey]
        score = SEVERITY.get(finding["kind"], 1) * weight
        scored.append((score, finding["key"], name))
    scored.sort(key=lambda entry: -entry[0])
    groups = causes(findings)
    grouped = sum(group["count"] for group in groups)
    return {
        "first": [{"key": key, "journey": journey, "score": score} for score, key, journey in scored[:top]],
        "journeys": dict(Counter(name for _, _, name in scored).most_common()),
        "byKey": {key: journey for _, key, journey in scored},
        "method": method,
        "causes": groups[:12],
        "summary": {"problems": len(findings), "grouped": grouped, "causes": len(groups)},
    }
