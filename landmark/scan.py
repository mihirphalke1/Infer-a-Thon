"""Check a whole page without a bug report: find problems, fix the safe ones, verify.

The browser audit (see browser.AUDIT) reports what assistive technology meets on the
rendered page. This module turns that into plain findings, writes source edits only for
problems with a mechanical, unambiguous fix, and later proves those edits in a fresh
browser. Everything that needs judgment (image descriptions, link and button names,
colors, the page language) is left to a person, with a recommended fix from suggest.py.
A recommendation becomes an edit only when a person accepts it.
"""

from html import escape, unescape
import re

from . import suggest
from .repairs import Markup, _apply, _set_attribute, propose_repairs
from .rules import RULES

SEPARATE_STYLES = re.compile(r"<link\b[^>]*\brel\s*=\s*[\"']?[^\"'>]*stylesheet", re.I)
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


_ORDER = ["label", "placeholder", "heading", "current", "disabled", "title", "lang", "button", "link", "image", "contrast",
          "labelname", "samelink", "langpart",
          # Found by using the page (behaviour.py) and by checking names are true (truth.py).
          "trap", "keyboard", "focus", "obscured", "order", "errors", "required", "reflow", "spacing", "target",
          "motion", "audio", "animation", "truth-image", "truth-link", "truth-label", "truth-heading"]
_ACCEPTED = {
    "aria-label": lambda value: f"Name it “{value}”.",
    "alt": lambda value: f"Describe it as “{value}”." if value else "Mark it as decoration, so screen readers skip it.",
    "title": lambda value: f"Call the page “{value}”.",
    "lang": lambda value: f"Set the page language to “{value}”.",
    "color": lambda value: f"Change the text color to {value}.",
    "background-color": lambda value: f"Change the background to {value}.",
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


def _descendants(element):
    pending = list(element.children)
    while pending:
        child = pending.pop()
        yield child
        pending.extend(child.children)


def _end(source, element):
    """Where an element's markup ends, or None when its end tag is missing."""
    if element.tag == "input":
        return element.start + len(element.opening)
    if element.closing is None:
        return None
    return source.find(">", element.closing) + 1 or None


def _runs(source, elements):
    """Labels and fields written side by side, with nothing but space between them."""
    parents = {id(element.parent): element.parent for element in elements
               if element.tag == "label" and element.parent is not None}
    for parent in parents.values():
        run, previous_end = [], None
        for child in parent.children:
            usable = (child.tag in _FIELDS and (child.attrs.get("type") or "text").lower() not in _UNLABELLED_TYPES
                      or child.tag == "label" and child.closing is not None
                      and not any(node.tag in _FIELDS for node in _descendants(child)))
            end = _end(source, child) if usable else None
            if end is None:
                if run:
                    yield run
                run, previous_end = [], None
                continue
            if run and source[previous_end:child.start].strip():
                yield run
                run = []
            run.append(child)
            previous_end = end
        if run:
            yield run


def _label_candidates(source, elements):
    """Pair each unconnected label with the field beside it, by field index.

    A run such as label, field, label, field puts labels first; field, label, field, label puts
    them after. A leftover field may trail the first kind or lead the second. Any other order is
    ambiguous, so those fields are returned as neighbours only.
    """
    fields = {id(element): index for index, element in
              enumerate(element for element in elements if element.tag in _FIELDS)}
    targets = {element.attrs.get("for") for element in elements if element.tag == "label"}
    found, neighbours = {}, {}
    for run in _runs(source, elements):
        kinds = [element.tag == "label" for element in run]
        if kinds[0]:
            while len(run) > 2 and not kinds[-1] and not kinds[-2]:
                run, kinds = run[:-1], kinds[:-1]
        else:
            while len(run) > 2 and not kinds[0] and not kinds[1]:
                run, kinds = run[1:], kinds[1:]
        paired = len(run) % 2 == 0 and all(first != second for first, second in zip(kinds, kinds[1:]))
        if not paired:
            for left, right in zip(run, run[1:]):
                label, field = (left, right) if left.tag == "label" else (right, left)
                if label.tag == "label" and field.tag in _FIELDS and "for" not in label.attrs:
                    neighbours.setdefault(fields[id(field)], []).append(_label_text(source, label))
            continue
        for left, right in zip(run[::2], run[1::2]):
            label, field = (left, right) if left.tag == "label" else (right, left)
            if "for" in label.attrs or any(name in field.attrs for name in ("aria-label", "aria-labelledby")):
                continue
            if field.attrs.get("id") and field.attrs["id"] in targets:
                continue
            text = _label_text(source, label)
            if text:
                found[fields[id(field)]] = (label, field, text)
    return found, neighbours


def _source_element(item, by_tag, counts):
    """The source element the browser reported, or None unless the match is certain."""
    written = by_tag.get(item.get("tag"), [])
    if not written or len(written) != counts.get(item["tag"]) or item["tagIndex"] >= len(written):
        return None
    element = written[item["tagIndex"]]
    for name in ("id", "class", "name", "type", "href", "src"):
        seen, wrote = item["attrs"].get(name), element.attrs.get(name)
        if (name in element.attrs) != (name in item["attrs"]) or (wrote or "") != (seen or ""):
            return None
    return element


def _short(text, limit=48):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _accept(source, element, suggestion, value, important):
    """The source edit for one accepted suggestion."""
    name = suggestion["attribute"]
    if name not in ("color", "background-color"):
        return _insert_attribute(element, name, value)
    # The new color replaces the old one instead of sitting after it.
    kept = [part.strip() for part in (element.attrs.get("style") or "").split(";")
            if part.strip() and part.split(":", 1)[0].strip().lower() != name]
    return _insert_attribute(element, "style", "; ".join(kept + [f"{name}: {value}{' !important' if important else ''}"]))


def _title_edit(source, elements, value):
    existing = next((element for element in elements if element.tag == "title"
                     and not any(element.inside(node) for node in elements if node.tag == "svg")), None)
    if existing is not None and existing.closing is not None:
        return existing.start + len(existing.opening), existing.closing, escape(value)
    head = next((element for element in elements if element.tag == "head"), None)
    if head is None or existing is not None:
        return None
    at = head.start + len(head.opening)
    return at, at, f"<title>{escape(value)}</title>"


def plan(source, state, reproduced, accepted=None, important=(), skipped=()):
    """Return (findings, patched source or None, proposal details).

    ``accepted`` maps finding keys to the values a person chose for them. Keys in ``important``
    need ``!important`` because the page's stylesheet would otherwise win. Keys in ``skipped`` are
    certain fixes the person left out: they go back to the person's list and the page keeps them as they are.
    """
    audit = state.get("audit") or {}
    accepted = accepted or {}
    findings = []
    try:
        # Lenient parsing keeps real-world pages usable; every label fix also requires the label
        # and its field to be written side by side in the source, so the pairing is never a guess.
        elements = Markup(source, lenient=True).elements
    except (ValueError, AssertionError):
        elements = []
    by_tag = {}
    for element in elements:
        by_tag.setdefault(element.tag, []).append(element)
    counts = audit.get("counts") or {}

    candidates, neighbours = _label_candidates(source, elements) if elements else ({}, {})
    taken = {element.attrs.get("id") for element in elements if element.attrs.get("id")}
    edits, fixed_labels, applied = [], {}, []

    def person(finding, item, suggestion, edit=None):
        """List a finding for a person, or apply it when the person already accepted the suggestion."""
        key = finding["key"]
        if suggestion:
            if suggestion["canApply"]:
                element = _source_element(item, by_tag, counts) if item is not None else None
                if edit is None and element is not None:
                    edit = lambda value: _accept(source, element, suggestion, value, key in important)
                if edit is None:
                    suggestion = {**suggestion, "canApply": False}
            finding["suggestion"] = suggestion
        value = suggest.clean_choice(suggestion, accepted[key]) if key in accepted else None
        change = edit(value) if value is not None else None
        if change is not None:
            edits.append(change)
            applied.append(key)
            finding.pop("person")
            finding["accepted"] = value
            finding["fix"] = (f"Mark this text as “{value}”." if finding["kind"] == "langpart"
                              else _ACCEPTED[suggestion["attribute"]](value))
        findings.append(finding)

    for field in (field for field in audit.get("fields", []) if not field["label"] and not field["named"]):
        candidate = candidates.get(field["index"])
        text = candidate[2] if candidate else None
        described = text or field.get("placeholder") or field.get("name") or ""
        finding = {"key": f'label:{field["index"]}', "kind": "label", "where": field["snippet"],
                   "title": "A form field has no name",
                   "detail": "A screen reader reads this field without saying what it’s for"
                             + (f" (“{described}”)." if described else ".")}
        if candidate and finding["key"] in skipped:
            finding.update(person=f"You left this fix out. It would connect the visible label “{text}” to its field.", skipped=True)
            findings.append(finding)
            continue
        if candidate:
            label, element, _ = candidate
            field_id = element.attrs.get("id") or _slug(text, taken)
            edits.append(_insert_attribute(label, "for", field_id))
            if not element.attrs.get("id"):
                edits.append(_insert_attribute(element, "id", field_id))
            finding["fix"] = f"Connect the visible label “{text}” to its field."
            fixed_labels[str(field["index"])] = text
            findings.append(finding)
            continue
        beside = [name for name in neighbours.get(field["index"], []) if name]
        if len(beside) == 1 and not field.get("placeholder"):
            finding["person"] = f"The label “{beside[0]}” is next to it, but it could belong to another field. A person should say which."
        elif beside:
            finding["person"] = "More than one label could belong to it. A person should say which."
        elif field.get("placeholder"):
            finding["kind"] = "placeholder"
            finding["title"] = "A form field has only a placeholder"
            finding["detail"] = (f"Its only name is the hint text “{field['placeholder']}”, which disappears "
                                 "as soon as someone starts typing.")
            finding["person"] = "It has no label connected to it, so a person should confirm its name."
        else:
            finding["person"] = "No label is written right beside it, so a person should confirm its name."
        person(finding, field if "attrs" in field else None, suggest.label(field, beside[0] if len(beside) == 1 else None))

    for field in audit.get("customFields", []):
        person({"key": f'label:{field["tag"]}:{field["tagIndex"]}', "kind": "label", "where": field["snippet"],
                "title": "A custom form field has no name",
                "detail": "A screen reader reads this field without saying what it’s for. An ordinary label doesn’t work on a custom field.",
                "person": "A person should confirm its name."}, field, suggest.label(field))
    for image in audit.get("images", []):
        person({"key": f'image:{image["index"]}', "kind": "image", "where": image["snippet"],
                "title": "An image has no description",
                "detail": "A screen reader can only say “image”, or reads out the file name.",
                "person": "Only a person knows what the image shows, or whether it’s just decoration."},
               image if "attrs" in image else None, suggest.image(image))
    for drawing in audit.get("drawings", []):
        person({"key": f'image:{drawing["tag"]}:{drawing["tagIndex"]}', "kind": "image", "where": drawing["snippet"],
                "title": "An image has no description",
                "detail": "The code says this is an image, but not what it shows.",
                "person": "Only a person knows what the image shows."}, drawing, suggest.drawing(drawing))
    for area in audit.get("areas", []):
        person({"key": f'link:area:{area["tagIndex"]}', "kind": "link", "where": area["snippet"],
                "title": "A link has no name",
                "detail": "A clickable part of an image has no name, so nobody knows where it goes.",
                "person": "Only a person knows where the link leads and what to call it."},
               area, {**suggest.link(area), "attribute": "alt"})
    for link in audit.get("links", []):
        person({"key": f'link:{link["index"]}', "kind": "link", "where": link["snippet"],
                "title": "A link has no name",
                "detail": "A screen reader says just “link”, so nobody knows where it goes.",
                "person": "Only a person knows where the link leads and what to call it."},
               link if "attrs" in link else None, suggest.link(link))
    # Buttons whose icons would give them the same name are told apart by the card they sit in.
    icon_names = [suggest.button(button)["value"] for button in audit.get("buttons", [])]
    for button, icon_name in zip(audit.get("buttons", []), icon_names):
        repeated = bool(icon_name) and icon_names.count(icon_name) > 1
        person({"key": f'button:{button["tag"]}:{button["tagIndex"]}', "kind": "button", "where": button["snippet"],
                "title": "A button has no name",
                "detail": "A screen reader says just “button”, so nobody knows what it does.",
                "person": "Only a person knows what the button does."}, button, suggest.button(button, repeated))
    if "name" in reproduced and "buttons" not in audit:
        count = state["name"]["unnamed"]
        findings.append({"key": "button", "kind": "button", "where": "",
                         "title": f'{count} button{"s have" if count != 1 else " has"} no name',
                         "detail": "A screen reader says just “button”.",
                         "person": "Only a person knows what each button does."})
    if not audit.get("lang", "x"):
        root = next((element for element in elements if element.tag == "html"), None)
        suggestion = suggest.language(audit)
        person({"key": "lang", "kind": "lang", "where": "<html>", "title": "The page language isn’t set",
                "detail": "Screen readers may read the page with the wrong accent and pronunciation.",
                "person": "A person should confirm which language the page is written in."}, None, suggestion,
               (lambda value: _insert_attribute(root, "lang", value)) if root is not None else None)
    if audit.get("title") == "":
        head = any(element.tag in ("head", "title") for element in elements)
        person({"key": "title", "kind": "title", "where": "<title>", "title": "The page has no title",
                "detail": "The browser tab and the screen reader have no name for this page.",
                "person": "A person should confirm what to call the page."}, None, suggest.title(audit),
               (lambda value: _title_edit(source, elements, value)) if head else None)
    # Without its stylesheets a page shows the browser's default colors, which say nothing about the real ones.
    for item in [] if SEPARATE_STYLES.search(source) else audit.get("contrast", []):
        person({"key": f'contrast:{item["index"]}', "kind": "contrast", "where": item["snippet"],
                "title": "Some text is hard to read",
                "detail": f'“{item["text"]}” has a contrast of {item["ratio"]}:1. It needs at least {item["needed"]}:1.',
                "person": f'“{_short(item["text"])}” is {item["ratio"]}:1 and needs {item["needed"]}:1. '
                          "Choosing new colors is a design decision, so a person should pick them."},
               item if "attrs" in item else None, suggest.contrast(item, audit.get("contrastCapped")))

    for item in audit.get("nameMismatch", []):
        person({"key": f'labelname:{item["tag"]}:{item["tagIndex"]}', "kind": "labelname", "where": item["snippet"],
                "title": "Its spoken name doesn’t match the words on screen",
                "detail": f'It shows “{_short(item["seen"])}”, but screen readers and voice control call it “{_short(item["name"])}”. '
                          f'Someone who says “click {_short(item["seen"], 30)}” can’t use it.',
                "person": "A person should confirm the name, starting with the words on screen."},
               item, suggest.label_in_name(item))
    for item in audit.get("sameName", []):
        person({"key": f'samelink:{item["index"]}', "kind": "samelink", "where": item["snippet"],
                "title": "Links with the same words go to different places",
                "detail": f'“{_short(item["name"], 40)}” leads to {item["destinations"]} different pages, and nothing around '
                          "this one says which. A screen reader listing the links hears the same words again and again.",
                "person": "A person should confirm what makes this link different."},
               item, suggest.same_link(item))
    for item in audit.get("langParts", []):
        person({"key": f'langpart:{item["tag"]}:{item["tagIndex"]}', "kind": "langpart", "where": item["snippet"],
                "title": "Text in another language isn’t marked",
                "detail": f'“{_short(item["text"])}” is written in {item["script"]} script, but the page says it is in another '
                          "language, so a screen reader reads it with the wrong voice.",
                "person": "A person should confirm which language it is."},
               item, suggest.language_part(item))
    wrong = suggest.wrong_language(audit) if audit.get("lang") else None
    if wrong:
        root = next((element for element in elements if element.tag == "html"), None)
        person({"key": "lang:wrong", "kind": "lang", "where": f'<html lang="{audit["lang"]}">',
                "title": "The page says it’s in the wrong language",
                "detail": f'The page says its language is “{audit["lang"]}”, but most of its words are {wrong[1]}. '
                          "A screen reader reads them with the wrong voice and pronunciation.",
                "person": "A person should confirm which language the page is written in."}, None,
               suggest.language(audit, trust_metadata=False),
               (lambda value: _insert_attribute(root, "lang", value)) if root is not None else None)

    patched = _apply(source, *edits) if edits else source
    playbooks = []
    for playbook in ("heading", "current", "disabled"):
        if playbook not in reproduced:
            continue
        title, detail, fix = _PLAYBOOK_FINDINGS[playbook]
        finding = {"key": playbook, "kind": playbook, "title": title, "detail": detail, "where": ""}
        candidate = propose_repairs(patched).get(playbook)
        if candidate is not None and playbook in skipped:
            finding.update(person=f"You left this fix out. {fix}", skipped=True)
        elif candidate is not None:
            patched = candidate
            playbooks.append(playbook)
            finding["fix"] = fix
        else:
            finding["person"] = "The page doesn’t match the safe pattern for this fix, so a person should decide."
            if playbook == "heading":
                finding["suggestion"] = suggest.main_heading(audit)
        findings.append(finding)
    if state.get("levelOne") == 0 and "heading" not in reproduced:
        title, detail, _ = _PLAYBOOK_FINDINGS["heading"]
        findings.append({"key": "heading", "kind": "heading", "title": title, "detail": detail, "where": "",
                         "person": "A person should choose which text is the page’s main title.",
                         "suggestion": suggest.main_heading(audit)})

    for finding in findings:
        finding["rule"] = RULES[finding["kind"]]
    findings.sort(key=lambda finding: _ORDER.index(finding["kind"]))
    if patched == source:
        return findings, None, None
    details = {"labels": fixed_labels, "playbooks": playbooks, "applied": applied,
               "fixed": [finding["key"] for finding in findings if "fix" in finding],
               "remaining": sorted(finding["key"] for finding in findings if "person" in finding)}
    return findings, patched, details


_KINDS = {"label": "field names", "image": "image descriptions", "link": "link names", "button": "button names",
          "lang": "page language", "title": "page title", "contrast": "text colors", "labelname": "spoken names",
          "samelink": "link names", "langpart": "language of parts"}
# What a label or an accepted suggestion may change about a field. Everything else must stay the same.
_FIELD_EDITS = {"label", "id", "snippet", "named", "attrs"}


def _check(label, passed, detail):
    return {"label": label, "passed": passed, "detail": detail}


def before_checks(findings):
    if not findings:
        return [_check("Whole-page check", True, "Chromium found none of the problems Landmark checks for.")]
    fixable = sum("fix" in finding for finding in findings)
    return [_check(finding["title"], False, finding["detail"]) for finding in findings[:12]] + [
        _check("Safe fixes available", bool(fixable), f"{fixable} of {len(findings)} problems have a safe, mechanical fix.")]


def _comparable(state, details):
    """Leave out what the approved edits change on purpose, so the other checks only see surprises."""
    if not (details["labels"] or details.get("applied")) or "heading" not in state:
        return state
    ignored = {"id", "label"} if details.get("applied") else {"id"}
    heading = {**state["heading"], "controls": [{key: value for key, value in control.items() if key not in ignored}
                                                for control in state["heading"]["controls"]]}
    if heading.get("title") and any(key.startswith("contrast:") for key in details.get("applied", [])):
        typography = list(heading["title"]["typography"])
        typography[4] = "changed on purpose"  # the color; see browser._DOM_INSPECTION
        heading["title"] = {**heading["title"], "typography": typography}
    return {**state, "heading": heading}


def verify(proposal, before, after, after_findings, verify_playbook):
    """Prove each fix in the fresh browser, and that nothing else changed."""
    details = proposal["scan"]
    checks = []
    left = {finding["key"]: finding for finding in after_findings}
    fields = {str(field["index"]): field for field in (after.get("audit") or {}).get("fields", [])}
    for index, text in details["labels"].items():
        field = fields.get(index)
        named = bool(field and field["label"] == text)
        checks.append(_check(f"“{text}” field has its name", named,
                             f'Chromium now reads the field as “{field["label"] if field and field["label"] else "unnamed"}”.'))
    kinds = {}
    for key in details.get("applied", []):
        kinds.setdefault(key.split(":")[0], []).append(key)
    for kind, keys in kinds.items():
        solved = sum(key not in left for key in keys)
        checks.append(_check(f"Accepted suggestions: {_KINDS[kind]}", solved == len(keys),
                             f"Chromium confirms {solved} of {len(keys)} as fixed."))
    for playbook in details["playbooks"]:
        checks.extend(verify_playbook(playbook, _comparable(before, details),
                                      _comparable(after, details)))
    surprises = sorted(set(left) - set(details["remaining"]))
    checks.append(_check("No new problems", not surprises,
                         "The only problems left are the ones listed for a person." if not surprises and left else
                         "No problems are left." if not surprises else
                         f"Chromium finds {len(surprises)} problem{'s' if len(surprises) != 1 else ''} that should not be there."))
    before_fields = [{key: value for key, value in field.items() if key not in _FIELD_EDITS}
                     for field in (before.get("audit") or {}).get("fields", [])]
    after_fields = [{key: value for key, value in field.items() if key not in _FIELD_EDITS}
                    for field in (after.get("audit") or {}).get("fields", [])]
    checks.append(_check("Every field still in place", before_fields == after_fields,
                         f"Compared {len(after_fields)} form fields before and after."))
    return checks
