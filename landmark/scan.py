"""Check a whole page without a bug report: find problems, fix the safe ones, verify.

The browser audit (see browser.AUDIT) reports what assistive technology meets on the
rendered page. This module turns that into plain findings, writes source edits only for
problems with a mechanical, unambiguous fix, and later proves those edits in a fresh
browser. Everything that needs judgment (image descriptions, link and button names,
colors, the page language) is listed for a person and never edited.
"""

from html import unescape
import re

from .repairs import Markup, _apply, _set_attribute, propose_repairs

_FIELDS = {"input", "select", "textarea"}
_UNLABELLED_TYPES = {"hidden", "submit", "reset", "button", "image"}
_PLAYBOOK_FINDINGS = {
    "heading": ("The page has no main title",
                "Screen-reader users jump to the main heading to learn what a page is about, and there isn’t one.",
                "Turn the visible title into the main heading, without changing how it looks."),
    "current": ("The current page isn’t announced",
                "The highlighted page number is shown only with color, so a screen reader doesn’t say it’s current.",
                "Mark the highlighted link as the current page."),
    "disabled": ("A disabled link sounds clickable",
                 "A greyed-out tab is read out as available.",
                 "Mark the greyed-out tab as disabled."),
}


def _label_text(source, label):
    if label.closing is None:
        return ""
    inner = source[label.start + len(label.opening):label.closing]
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]*>", " ", inner))).strip()


def _slug(text, taken):
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "field"
    if not base[0].isalpha():
        base = f"field-{base}"
    candidate, number = base, 2
    while candidate in taken:
        candidate, number = f"{base}-{number}", number + 1
    taken.add(candidate)
    return candidate


def _insert_attribute(element, name, value):
    """Add an attribute to an opening tag, before a self-closing slash if there is one."""
    start, end, replacement = _set_attribute(element, name, value)
    if name not in element.attrs and element.opening.rstrip().endswith("/>"):
        slash = element.start + element.opening.rstrip().rfind("/")
        return slash, slash, f"{replacement.strip()} "
    return start, end, replacement


def _label_candidates(source, elements):
    """Labels written right before their field but never connected to it, by field index."""
    fields = [element for element in elements if element.tag in _FIELDS]
    targets = {element.attrs.get("for") for element in elements if element.tag == "label"}
    found = {}
    for label in (element for element in elements if element.tag == "label"):
        if "for" in label.attrs or label.parent is None or label.closing is None:
            continue
        if any(child.tag in _FIELDS for child in elements if child.inside(label)):
            continue
        siblings = label.parent.children
        position = siblings.index(label)
        field = siblings[position + 1] if position + 1 < len(siblings) else None
        if field is None or field.tag not in _FIELDS:
            continue
        if (field.attrs.get("type") or "text").lower() in _UNLABELLED_TYPES:
            continue
        if any(name in field.attrs for name in ("aria-label", "aria-labelledby")):
            continue
        if field.attrs.get("id") and field.attrs["id"] in targets:
            continue
        label_end = source.find(">", label.closing) + 1
        if not label_end or source[label_end:field.start].strip():
            continue
        text = _label_text(source, label)
        if text:
            found[fields.index(field)] = (label, field, text)
    return found


def _short(text, limit=48):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def plan(source, state, reproduced):
    """Return (findings, patched source or None, proposal details)."""
    audit = state.get("audit") or {}
    findings = []
    try:
        # Lenient parsing keeps real-world pages usable; every label fix also requires the label
        # and its field to be written side by side in the source, so the pairing is never a guess.
        elements = Markup(source, lenient=True).elements
    except (ValueError, AssertionError):
        elements = []

    candidates = _label_candidates(source, elements) if elements else {}
    taken = {element.attrs.get("id") for element in elements if element.attrs.get("id")}
    unnamed_fields = [field for field in audit.get("fields", []) if not field["label"] and not field["named"]]
    edits, fixed_labels = [], {}
    for field in unnamed_fields:
        candidate = candidates.get(field["index"])
        text = candidate[2] if candidate else None
        described = text or field.get("placeholder") or field.get("name") or ""
        finding = {"key": f'label:{field["index"]}', "kind": "label", "where": field["snippet"],
                   "title": "A form field has no name",
                   "detail": "A screen reader reads this field without saying what it’s for"
                             + (f" (“{described}”)." if described else ".")}
        if not candidate and field.get("placeholder"):
            finding["title"] = "A form field has only a placeholder"
            finding["detail"] = (f"Its only name is the hint text “{field['placeholder']}”, which disappears "
                                 "as soon as someone starts typing.")
        if candidate:
            label, element, _ = candidate
            field_id = element.attrs.get("id") or _slug(text, taken)
            edits.append(_insert_attribute(label, "for", field_id))
            if not element.attrs.get("id"):
                edits.append(_insert_attribute(element, "id", field_id))
            finding["fix"] = f"Connect the visible label “{text}” to its field."
            fixed_labels[str(field["index"])] = text
        else:
            finding["person"] = "There’s no visible label next to it, so a person needs to write one."
        findings.append(finding)

    patched = _apply(source, *edits) if edits else source
    playbooks = []
    for playbook in ("heading", "current", "disabled"):
        if playbook not in reproduced:
            continue
        title, detail, fix = _PLAYBOOK_FINDINGS[playbook]
        finding = {"key": playbook, "kind": playbook, "title": title, "detail": detail, "where": ""}
        candidate = propose_repairs(patched).get(playbook)
        if candidate is not None:
            patched = candidate
            playbooks.append(playbook)
            finding["fix"] = fix
        else:
            finding["person"] = "The page doesn’t match the safe pattern for this fix, so a person should decide."
        findings.append(finding)

    for image in audit.get("images", []):
        findings.append({"key": f'image:{image["index"]}', "kind": "image", "where": image["snippet"],
                         "title": "An image has no description",
                         "detail": "A screen reader can only say “image”, or reads out the file name.",
                         "person": "Only a person knows what the image shows, or whether it’s just decoration."})
    for link in audit.get("links", []):
        findings.append({"key": f'link:{link["index"]}', "kind": "link", "where": link["snippet"],
                         "title": "A link has no name",
                         "detail": "A screen reader says just “link”, so nobody knows where it goes.",
                         "person": "Only a person knows where the link leads and what to call it."})
    if "name" in reproduced:
        count = state["name"]["unnamed"]
        findings.append({"key": "button", "kind": "button", "where": "",
                         "title": f'{count} button{"s have" if count != 1 else " has"} no name',
                         "detail": "A screen reader says just “button”.",
                         "person": "Only a person knows what each button does."})
    if not audit.get("lang", "x"):
        findings.append({"key": "lang", "kind": "lang", "where": "<html>", "title": "The page language isn’t set",
                         "detail": "Screen readers may read the page with the wrong accent and pronunciation.",
                         "person": "Tell the page which language it’s written in, for example lang=\"en\"."})
    for item in audit.get("contrast", []):
        findings.append({"key": f'contrast:{item["index"]}', "kind": "contrast", "where": item["snippet"],
                         "title": "Some text is hard to read",
                         "detail": f'“{item["text"]}” has a contrast of {item["ratio"]}:1. It needs at least {item["needed"]}:1.',
                         "person": f'“{_short(item["text"])}” is {item["ratio"]}:1 and needs {item["needed"]}:1. '
                                   "Choosing new colors is a design decision, so a person should pick them."})

    if patched == source:
        return findings, None, None
    details = {"labels": fixed_labels, "playbooks": playbooks,
               "fixed": [finding["key"] for finding in findings if "fix" in finding],
               "remaining": sorted(finding["key"] for finding in findings if "person" in finding)}
    return findings, patched, details


def _check(label, passed, detail):
    return {"label": label, "passed": passed, "detail": detail}


def before_checks(findings):
    if not findings:
        return [_check("Whole-page check", True, "Chromium found none of the problems Landmark checks for.")]
    fixable = sum("fix" in finding for finding in findings)
    return [_check(finding["title"], False, finding["detail"]) for finding in findings[:12]] + [
        _check("Safe fixes available", bool(fixable), f"{fixable} of {len(findings)} problems have a safe, mechanical fix.")]


def _without_field_ids(state, details):
    """Label fixes add ids to fields on purpose; other checks should not count that as a change."""
    if not details["labels"] or "heading" not in state:
        return state
    heading = {**state["heading"], "controls": [{key: value for key, value in control.items() if key != "id"}
                                                for control in state["heading"]["controls"]]}
    return {**state, "heading": heading}


def verify(proposal, before, after, after_findings, verify_playbook):
    """Prove each fix in the fresh browser, and that nothing else changed."""
    details = proposal["scan"]
    checks = []
    fields = {str(field["index"]): field for field in (after.get("audit") or {}).get("fields", [])}
    for index, text in details["labels"].items():
        field = fields.get(index)
        named = bool(field and field["label"] == text)
        checks.append(_check(f"“{text}” field has its name", named,
                             f'Chromium now reads the field as “{field["label"] if field and field["label"] else "unnamed"}”.'))
    for playbook in details["playbooks"]:
        checks.extend(verify_playbook(playbook, _without_field_ids(before, details),
                                      _without_field_ids(after, details)))
    remaining = sorted(finding["key"] for finding in after_findings)
    checks.append(_check("No new problems", remaining == details["remaining"],
                         "The only problems left are the ones listed for a person."
                         if remaining == details["remaining"] else
                         f"Chromium now finds {len(remaining)} problems instead of the {len(details['remaining'])} left for a person."))
    before_fields = [{key: value for key, value in field.items() if key not in {"label", "id", "snippet"}}
                     for field in (before.get("audit") or {}).get("fields", [])]
    after_fields = [{key: value for key, value in field.items() if key not in {"label", "id", "snippet"}}
                    for field in (after.get("audit") or {}).get("fields", [])]
    checks.append(_check("Every field still in place", before_fields == after_fields,
                         f"Compared {len(after_fields)} form fields before and after."))
    return checks
