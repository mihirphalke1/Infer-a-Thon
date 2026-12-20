"""The published rule behind each kind of problem Landmark reports."""

_W3C = "https://www.w3.org/WAI/WCAG22"
_ACT = "https://act-rules.github.io/rules/"


def _rule(criterion, name, level, understanding, technique, act=None):
    folder = {"H": "html", "G": "general", "A": "aria", "C": "css", "F": "failures"}[technique[0]]
    return {"criterion": criterion, "name": name, "level": level,
            "url": f"{_W3C}/Understanding/{understanding}",
            "technique": technique, "techniqueUrl": f"{_W3C}/Techniques/{folder}/{technique}",
            "actRule": act, "actUrl": _ACT + act if act else None}


RULES = {
    "label": _rule("4.1.2", "Name, Role, Value", "A", "name-role-value", "H44", "e086e5"),
    # Browsers fall back to the hint text as a name, so this is about instructions that disappear, not a missing name.
    "placeholder": _rule("3.3.2", "Labels or Instructions", "A", "labels-or-instructions", "H44"),
    "image": _rule("1.1.1", "Non-text Content", "A", "non-text-content", "H37", "23a2a8"),
    "link": _rule("2.4.4", "Link Purpose (In Context)", "A", "link-purpose-in-context", "ARIA8", "c487ae"),
    "button": _rule("4.1.2", "Name, Role, Value", "A", "name-role-value", "ARIA14", "97a4e1"),
    "contrast": _rule("1.4.3", "Contrast (Minimum)", "AA", "contrast-minimum", "G18", "afw4f7"),
    "lang": _rule("3.1.1", "Language of Page", "A", "language-of-page", "H57", "b5c3f8"),
    "title": _rule("2.4.2", "Page Titled", "A", "page-titled", "H25", "2779a5"),
    # WCAG does not require a level-one heading. It is W3C's advice, so it is reported as good practice.
    "heading": _rule("1.3.1", "Info and Relationships", "Good practice", "info-and-relationships", "G141"),
    "current": _rule("1.3.1", "Info and Relationships", "A", "info-and-relationships", "ARIA26"),
    "disabled": _rule("4.1.2", "Name, Role, Value", "A", "name-role-value", "ARIA5"),
    "labelname": _rule("2.5.3", "Label in Name", "A", "label-in-name", "G208", "2ee8b8"),
    "samelink": _rule("2.4.4", "Link Purpose (In Context)", "A", "link-purpose-in-context", "ARIA8", "5effbb"),
    "langpart": _rule("3.1.2", "Language of Parts", "AA", "language-of-parts", "H58"),
    # Found by using the page, not by reading it. See behaviour.py.
    "keyboard": _rule("2.1.1", "Keyboard", "A", "keyboard", "G202"),
    "trap": _rule("2.1.2", "No Keyboard Trap", "A", "no-keyboard-trap", "G21"),
    "order": _rule("2.4.3", "Focus Order", "A", "focus-order", "F44"),
    "focus": _rule("2.4.7", "Focus Visible", "AA", "focus-visible", "G149"),
    "obscured": _rule("2.4.11", "Focus Not Obscured (Minimum)", "AA", "focus-not-obscured-minimum", "C43"),
    "reflow": _rule("1.4.10", "Reflow", "AA", "reflow", "C32"),
    "spacing": _rule("1.4.12", "Text Spacing", "AA", "text-spacing", "C36"),
    "motion": _rule("2.2.2", "Pause, Stop, Hide", "A", "pause-stop-hide", "G4"),
    "animation": _rule("2.3.3", "Animation from Interactions", "AAA", "animation-from-interactions", "C39"),
    "audio": _rule("1.4.2", "Audio Control", "A", "audio-control", "G170"),
    "target": _rule("2.5.8", "Target Size (Minimum)", "AA", "target-size-minimum", "C42"),
    "required": _rule("3.3.2", "Labels or Instructions", "A", "labels-or-instructions", "ARIA2"),
    "errors": _rule("3.3.1", "Error Identification", "A", "error-identification", "ARIA21"),
    # Checked with Superlinked SIE: a name exists, but is it true? See truth.py.
    "truth-image": _rule("1.1.1", "Non-text Content", "A", "non-text-content", "G94"),
    "truth-link": _rule("2.4.4", "Link Purpose (In Context)", "A", "link-purpose-in-context", "G91"),
    "truth-label": _rule("2.4.6", "Headings and Labels", "AA", "headings-and-labels", "G131"),
    "truth-heading": _rule("2.4.6", "Headings and Labels", "AA", "headings-and-labels", "G130"),
}
