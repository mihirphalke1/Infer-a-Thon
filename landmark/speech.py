"""Hear a page the way a screen reader user does.

Chromium's accessibility tree is what a screen reader reads. This turns it into the
words a screen reader would say ("button", "link, Home", "image") and speaks them with
Superlinked SIE's text-to-speech model (Kokoro). Before a fix: "button, button, link,
image". After: "button, Add to cart". It's for the people who build pages and have
never heard one.
"""

from base64 import b64decode
import re

from . import sie

VOICE_MODEL = "hexgrad/Kokoro-82M"
LIMIT = 2800  # characters SIE speaks in one go
AUDIO_MOST = 32 * 1024 * 1024  # about three minutes of speech, sent as base64 WAV

_ROLES = {"img": "image", "textbox": "edit text", "combobox": "combo box", "searchbox": "search edit text",
          "listitem": "", "list": "list", "navigation": "navigation", "banner": "banner", "contentinfo": "content info",
          "main": "main", "paragraph": "", "text": "", "generic": "", "group": "", "separator": "", "LabelText": ""}


def words(outline, limit=LIMIT):
    """The page's accessibility tree as a screen reader would read it, line by line."""
    spoken = phrases(outline, limit)
    return ". ".join(spoken) + ("." if spoken else "")


# Roles whose name is all a screen reader says: the words inside them aren't read again.
_NAME_ONLY = {"link", "button", "heading", "checkbox", "radio", "switch", "tab", "menuitem", "option", "img", "image"}


def phrases(outline, limit=LIMIT):
    """What a screen reader says for each line of the accessibility tree, in order."""
    spoken, named = [], []  # named: the indents of the named items the current line sits inside
    for line in (outline or "").splitlines():
        indent = len(line) - len(line.lstrip())
        # A line whose name has a colon is written in YAML quotes: - 'link "View: Day pack"':
        quoted = re.match(r"(\s*- )'(.*)'(:?)\s*$", line)
        if quoted:
            line = quoted[1] + quoted[2].replace("''", "'") + quoted[3]
        match = re.match(r'\s*- ([\w-]+)(?: "((?:[^"\\]|\\.)*)")?(?:\s*\[([^\]]*)\])?:?\s*(.*)$', line)
        if not match:
            continue
        while named and named[-1] >= indent:
            named.pop()
        role, name, state, rest = match.groups()
        if role == "text":
            if named:  # a screen reader says the name of a named link or button, not the words inside it again
                continue
            phrase = rest.strip().strip('"')
        else:
            label = _ROLES.get(role, role)
            level = re.search(r"level=(\d)", state or "")
            if role == "heading" and level:
                label = f"heading level {level[1]}"
            text = (name or rest.strip().strip('"')).replace('\\"', '"')
            if name and role in _NAME_ONLY:
                named.append(indent)
            phrase = ", ".join(part for part in (label, text) if part)
        if phrase:
            spoken.append(phrase)
        if sum(len(part) + 2 for part in spoken) > limit:
            spoken.pop()
            break
    return spoken


def speak(text):
    """WAV bytes, or None when SIE isn't configured (the browser's own voice is used instead)."""
    if not text or sie.target() is None:
        return None
    response, _ = sie.call(f"/v1/extract/{VOICE_MODEL}", {
        "items": [{"text": text[:LIMIT]}], "params": {"options": {"voice": "af_heart", "speed": 1.1}}},
        timeout=90, most=AUDIO_MOST)
    audio = (response.get("items") or [{}])[0].get("data", {}).get("audio")
    return b64decode(audio) if audio else None
