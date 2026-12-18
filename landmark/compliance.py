"""A draft conformance report (the WCAG part of an ACR / VPAT) built from a check's evidence.

Buyers, public bodies and the European Accessibility Act ask for one, and it usually
costs thousands from a consultant. Landmark fills in what its checks can show and is
plain about the rest:

- "Does not support": Landmark found a problem for this criterion, listed with proof.
- "No problems found by Landmark's checks": its checks for this criterion passed. That is
  not proof of conformance, because automated checks cover only part of a criterion.
- "Not tested": Landmark has no check for it. A person has to review it.

It never writes "Supports". A person must review the draft before it is published.
"""

from datetime import date
from html import escape

from .pullrequest import short_snippet

# Every WCAG 2.2 success criterion at Level A and AA.
CRITERIA = [
    ("1.1.1", "Non-text Content", "A"), ("1.2.1", "Audio-only and Video-only (Prerecorded)", "A"),
    ("1.2.2", "Captions (Prerecorded)", "A"), ("1.2.3", "Audio Description or Media Alternative (Prerecorded)", "A"),
    ("1.2.4", "Captions (Live)", "AA"), ("1.2.5", "Audio Description (Prerecorded)", "AA"),
    ("1.3.1", "Info and Relationships", "A"), ("1.3.2", "Meaningful Sequence", "A"), ("1.3.3", "Sensory Characteristics", "A"),
    ("1.3.4", "Orientation", "AA"), ("1.3.5", "Identify Input Purpose", "AA"), ("1.4.1", "Use of Color", "A"),
    ("1.4.2", "Audio Control", "A"), ("1.4.3", "Contrast (Minimum)", "AA"), ("1.4.4", "Resize Text", "AA"),
    ("1.4.5", "Images of Text", "AA"), ("1.4.10", "Reflow", "AA"), ("1.4.11", "Non-text Contrast", "AA"),
    ("1.4.12", "Text Spacing", "AA"), ("1.4.13", "Content on Hover or Focus", "AA"), ("2.1.1", "Keyboard", "A"),
    ("2.1.2", "No Keyboard Trap", "A"), ("2.1.4", "Character Key Shortcuts", "A"), ("2.2.1", "Timing Adjustable", "A"),
    ("2.2.2", "Pause, Stop, Hide", "A"), ("2.3.1", "Three Flashes or Below Threshold", "A"), ("2.4.1", "Bypass Blocks", "A"),
    ("2.4.2", "Page Titled", "A"), ("2.4.3", "Focus Order", "A"), ("2.4.4", "Link Purpose (In Context)", "A"),
    ("2.4.5", "Multiple Ways", "AA"), ("2.4.6", "Headings and Labels", "AA"), ("2.4.7", "Focus Visible", "AA"),
    ("2.4.11", "Focus Not Obscured (Minimum)", "AA"), ("2.5.1", "Pointer Gestures", "A"), ("2.5.2", "Pointer Cancellation", "A"),
    ("2.5.3", "Label in Name", "A"), ("2.5.4", "Motion Actuation", "A"), ("2.5.7", "Dragging Movements", "AA"),
    ("2.5.8", "Target Size (Minimum)", "AA"), ("3.1.1", "Language of Page", "A"), ("3.1.2", "Language of Parts", "AA"),
    ("3.2.1", "On Focus", "A"), ("3.2.2", "On Input", "A"), ("3.2.3", "Consistent Navigation", "AA"),
    ("3.2.4", "Consistent Identification", "AA"), ("3.2.6", "Consistent Help", "A"), ("3.3.1", "Error Identification", "A"),
    ("3.3.2", "Labels or Instructions", "A"), ("3.3.3", "Error Suggestion", "AA"),
    ("3.3.4", "Error Prevention (Legal, Financial, Data)", "AA"), ("3.3.7", "Redundant Entry", "A"),
    ("3.3.8", "Accessible Authentication (Minimum)", "AA"), ("4.1.2", "Name, Role, Value", "A"), ("4.1.3", "Status Messages", "AA"),
]
# What Landmark checks for each criterion it has a check for.
TESTED = {
    "1.1.1": "images without a description, and descriptions that don’t match the picture (with SIE)",
    "1.3.1": "a main heading, and the current page in pagination",
    "1.4.2": "sound that plays by itself",
    "1.4.3": "text contrast against what is really painted behind it",
    "1.4.10": "sideways scrolling at a 320-pixel width",
    "1.4.12": "text cut off with WCAG’s wider spacing",
    "2.1.1": "controls that look clickable but the keyboard can’t reach",
    "2.1.2": "focus that goes round in circles outside a dialog",
    "2.2.2": "moving content and video that play with no pause",
    "2.4.2": "a page title",
    "2.4.3": "positive tabindex",
    "2.4.4": "links without a name, links with the same words going to different places, and link text that doesn’t match its destination (with SIE)",
    "2.4.6": "labels and headings that don’t match what they label (with SIE)",
    "2.4.7": "a visible change when a control gets keyboard focus",
    "2.4.11": "focused controls hidden by sticky bars",
    "2.5.3": "accessible names that leave out the words on screen",
    "2.5.8": "targets under 24 by 24 pixels without enough space",
    "3.1.1": "a page language, and whether it matches the words",
    "3.1.2": "text in another script without its own language",
    "3.3.1": "errors that appear without being announced (live pages)",
    "3.3.2": "fields named only by a placeholder, and required fields marked only with a star",
    "4.1.2": "form fields, buttons and links without a name, and disabled tabs that sound clickable",
}


def rows(findings):
    by_criterion = {}
    for finding in findings:
        by_criterion.setdefault(finding["rule"]["criterion"], []).append(finding)
    table = []
    for number, name, level in CRITERIA:
        found = by_criterion.get(number, [])
        if found:
            status = "Does not support"
        elif number in TESTED:
            status = "No problems found by Landmark’s checks"
        else:
            status = "Not tested"
        table.append({"criterion": number, "name": name, "level": level, "status": status,
                      "checked": TESTED.get(number), "problems": found})
    return table


def render(result, page):
    table = rows(result.get("findings") or [])
    counts = {}
    for row in table:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    body = []
    for row in table:
        problems = "".join(f"<li>{escape(finding['title'])}<br><code>{escape(short_snippet(finding.get('where'))[:120])}</code></li>"
                           for finding in row["problems"][:5])
        more = f"<li>and {len(row['problems']) - 5} more</li>" if len(row["problems"]) > 5 else ""
        remarks = (f"<ul>{problems}{more}</ul>" if row["problems"] else
                   f"Checked: {escape(row['checked'])}. Review by hand to confirm." if row["checked"] else
                   "A person needs to review this criterion.")
        body.append(f"<tr><th scope=\"row\">{row['criterion']} {escape(row['name'])}</th><td>{row['level']}</td>"
                    f"<td>{escape(row['status'])}</td><td>{remarks}</td></tr>")
    summary = ", ".join(f"{count} {status.lower()}" for status, count in counts.items())
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Draft accessibility conformance report: {escape(page)}</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:70rem;margin:2rem auto;padding:0 1rem;color:#1b1b1b}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #bbb;padding:.5rem;vertical-align:top;text-align:left}}
thead th{{background:#f0f0f0}}code{{font-size:.85em;word-break:break-all}}.note{{background:#fff4d6;padding:1rem;border-left:4px solid #b26a00}}</style>
</head><body>
<h1>Draft accessibility conformance report</h1>
<p><strong>Page:</strong> {escape(page)}<br><strong>Standard:</strong> WCAG 2.2, Levels A and AA<br>
<strong>Date:</strong> {date.today().isoformat()}<br><strong>Prepared with:</strong> Landmark, automated checks in Chromium</p>
<p class="note"><strong>This is a draft, not a claim of conformance.</strong> Automated checks cover only part of each criterion.
A person must review every row before this is published as an Accessibility Conformance Report (VPAT® 2.5, WCAG edition).
Landmark never marks a criterion as “Supports”.</p>
<p>Summary: {escape(summary)}.</p>
<table><thead><tr><th scope="col">Criterion</th><th scope="col">Level</th><th scope="col">Status</th><th scope="col">Evidence and remarks</th></tr></thead>
<tbody>{''.join(body)}</tbody></table>
</body></html>
"""
