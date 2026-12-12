"""Draft a recommended fix for each problem that needs a person.

Every suggestion is built from evidence already on the page (a caption, an icon's name, a
tooltip, a link's address, the measured colors) and says what it was based on. No model writes
these drafts. A suggestion never becomes an edit until a person accepts it, and an accepted
suggestion still goes through approval and the fresh-browser recheck.
"""

from colorsys import hls_to_rgb, rgb_to_hls
import re
from urllib.parse import unquote, urlsplit

# Icon names that mean the same thing across the common icon sets.
_ICONS = {
    "menu": "Menu", "hamburger": "Menu", "bars": "Menu", "navicon": "Menu", "sidebar": "Menu", "toggler": "Menu",
    "search": "Search", "magnify": "Search", "magnifier": "Search", "magnifying": "Search",
    "close": "Close", "times": "Close", "xmark": "Close", "dismiss": "Close", "cancel": "Cancel",
    "prev": "Previous", "previous": "Previous", "next": "Next",
    "cart": "Shopping cart", "basket": "Shopping basket", "bag": "Shopping bag",
    "user": "Account", "account": "Account", "profile": "Profile", "login": "Log in", "logout": "Log out",
    "trash": "Delete", "delete": "Delete", "remove": "Remove", "edit": "Edit", "pencil": "Edit",
    "plus": "Add", "add": "Add", "save": "Save", "print": "Print", "share": "Share",
    "download": "Download", "upload": "Upload", "copy": "Copy", "filter": "Filter", "sort": "Sort",
    "settings": "Settings", "gear": "Settings", "cog": "Settings", "help": "Help", "question": "Help",
    "info": "More information", "home": "Home", "house": "Home", "bell": "Notifications",
    "notification": "Notifications", "notifications": "Notifications",
    "heart": "Favourite", "favorite": "Favourite", "favourite": "Favourite", "star": "Favourite",
    "bookmark": "Bookmark", "play": "Play", "pause": "Pause", "stop": "Stop", "mute": "Mute", "volume": "Volume",
    "calendar": "Calendar", "envelope": "Email", "mail": "Email", "email": "Email", "phone": "Phone",
    "refresh": "Refresh", "reload": "Refresh", "expand": "Expand", "collapse": "Collapse", "undo": "Undo", "redo": "Redo",
    "facebook": "Facebook", "twitter": "Twitter", "x-twitter": "X", "instagram": "Instagram",
    "linkedin": "LinkedIn", "youtube": "YouTube", "github": "GitHub", "whatsapp": "WhatsApp",
    "telegram": "Telegram", "tiktok": "TikTok", "pinterest": "Pinterest", "reddit": "Reddit",
    "discord": "Discord", "mastodon": "Mastodon", "rss": "RSS feed", "slack": "Slack", "medium": "Medium",
}
_SITES = {"facebook.com": "Facebook", "twitter.com": "Twitter", "x.com": "X", "instagram.com": "Instagram",
          "linkedin.com": "LinkedIn", "youtube.com": "YouTube", "github.com": "GitHub", "wa.me": "WhatsApp",
          "whatsapp.com": "WhatsApp", "t.me": "Telegram", "tiktok.com": "TikTok", "pinterest.com": "Pinterest",
          "reddit.com": "Reddit", "discord.gg": "Discord", "discord.com": "Discord", "medium.com": "Medium"}
_SCRIPTS = [("ja", r"[぀-ヿ]", "Japanese"), ("ko", r"[가-힯]", "Korean"),
            ("zh", r"[一-鿿]", "Chinese"), ("hi", r"[ऀ-ॿ]", "Hindi"),
            ("bn", r"[ঀ-৿]", "Bengali"), ("ta", r"[஀-௿]", "Tamil"),
            ("te", r"[ఀ-౿]", "Telugu"), ("ar", r"[؀-ۿ]", "Arabic"),
            ("he", r"[֐-׿]", "Hebrew"), ("th", r"[฀-๿]", "Thai"),
            ("ru", r"[Ѐ-ӿ]", "Russian"), ("el", r"[Ͱ-Ͽ]", "Greek")]
_WORDS = {
    "en": ("English", "the and of to in is for with that this your you are on our from"),
    "es": ("Spanish", "el los las una que para con por del más su está nuestro sobre"),
    "fr": ("French", "le les des une est pour dans avec sur vous nous votre et du"),
    "de": ("German", "der die das und ist für mit auf nicht ein eine sie wir zu"),
    "pt": ("Portuguese", "os uma que para com não por mais você seu são do da em"),
    "it": ("Italian", "il gli una che per con non più della sono di nel è"),
    "nl": ("Dutch", "de het een van en voor met niet zijn op je wij ook"),
}
_JUNK_NAME = re.compile(r"^(img|image|photo|pic|picture|dsc|screenshot|untitled|unnamed|banner|thumb|thumbnail|icon|"
                        r"logo|spacer|pixel|blank|placeholder|default|hero|background|bg|asset|file|download)?[\s\d_-]*$", re.I)


def _words(text):
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", unquote(str(text)))
    text = re.sub(r"[\s_+.\-\[\]]+", " ", text).strip()
    return text[:1].upper() + text[1:].lower() if text else ""


def _file_words(address):
    """Readable words from a file name, or nothing when the name is a number, a hash or a size."""
    name = urlsplit(address or "").path.rsplit("/", 1)[-1]
    name = re.sub(r"\.[a-z0-9]{2,5}$", "", unquote(name), flags=re.I)
    name = re.sub(r"[@_-]?(\d+x(\d+)?|\d+w|[23]x|min|scaled|\d{4,})(?=$|[_.-])", "", name, flags=re.I)
    if _JUNK_NAME.match(name) or re.fullmatch(r"[0-9a-f-]{8,}", name, re.I):
        return ""
    parts = [part for part in re.split(r"[\s_+.-]+", name) if part]
    if not parts or any(len(part) > 18 or re.search(r"\d.*[a-z].*\d|[a-z]\d[a-z]", part, re.I) for part in parts):
        return ""
    words = _words(name)
    return words if len(words) >= 3 and re.search(r"[aeiouy]", words, re.I) else ""


def _icon_name(text):
    for token in re.split(r"[\s#/]+", text.lower()):
        token = re.sub(r"\.(svg|png|gif|webp|jpe?g)$", "", token)
        token = re.sub(r"^(fa|fab|fas|far|bi|ti|mdi|icon|ico|glyphicon|lucide|feather|ph|ri|i|btn|navbar)[-_]+", "", token)
        if token in _ICONS:
            return _ICONS[token]
        parts = re.split(r"[-_]+", token)
        # "chevron-left" points somewhere but does not say what it does, so arrows are never guessed.
        if len(parts) <= 3 and not {"left", "right", "up", "down"} & set(parts):
            found = {_ICONS[part] for part in parts if part in _ICONS}
            if len(found) == 1:
                return found.pop()
    return None


def _from_hints(hints):
    for kind, value in hints or []:
        if kind == "tooltip":
            return value, "the tooltip text already in the code"
    for kind, value in hints or []:
        name = _icon_name(value) if kind in ("icon", "class", "image") else None
        if name:
            return name, "the name of its icon"
    return None


def _suggestion(value, basis, summary, **extra):
    return {"value": value, "basis": basis, "summary": summary, "canApply": True, **extra}


def label(field, neighbour=None):
    kind = (field.get("type") or "").lower()
    choice = kind in ("checkbox", "radio")
    for value, basis in ((neighbour, "the visible text beside it"), (field.get("nearby"), "the visible text beside it"),
                         (None if choice else field.get("placeholder"), "its hint text"),
                         (_words(field.get("name") or ""), "the field’s name in the code"),
                         ({"email": "Email address", "password": "Password", "search": "Search", "tel": "Phone number"}.get(kind),
                          "the type of field")):
        value = " ".join((value or "").split()).strip(" *:…")
        if len(value) > 1 and len(value) <= 80 and re.search(r"[^\W\d_]{2}", value):
            return _suggestion(value, basis, f"Name the field “{value}”.", attribute="aria-label")
    return _suggestion("", "nothing on the page says what it is for", "Type what the field is for.",
                       attribute="aria-label", needsInput=True)


def image(item):
    if item.get("caption"):
        return _suggestion(item["caption"], "its caption", f"Describe it as “{item['caption']}”.", attribute="alt")
    if item.get("controlText"):
        return _suggestion("", f"the link or button already says “{item['controlText'][:40]}”",
                           "Mark it as decoration, so it isn’t read out twice.", attribute="alt", decorative=True)
    words = _file_words((item.get("attrs") or {}).get("src"))
    if words:
        return _suggestion(words, "its file name. Landmark can’t see the picture, so check this one",
                           f"Describe it as “{words}”.", attribute="alt")
    return _suggestion("", "nothing on the page says what it shows",
                       "Type what the picture shows, or mark it as decoration.", attribute="alt", needsInput=True)


def drawing(item):
    found = _from_hints(item.get("hints"))
    value, basis = found if found else (item.get("caption", ""), "its caption")
    if value:
        return _suggestion(value[:120], basis, f"Describe it as “{value[:120]}”.", attribute="aria-label")
    return _suggestion("", "nothing on the page says what it shows", "Type what the picture shows.",
                       attribute="aria-label", needsInput=True)


def link(item):
    found = _from_hints(item.get("hints"))
    href = (item.get("attrs") or {}).get("href") or ""
    if not found:
        address = urlsplit(href)
        host = (address.hostname or "").removeprefix("www.")
        path = [part for part in address.path.split("/") if part]
        last = _file_words(path[-1]) if path else ""
        if address.scheme == "mailto":
            found = f"Email {address.path}", "its address"
        elif address.scheme == "tel":
            found = f"Call {unquote(address.path)}", "its phone number"
        elif host in _SITES:
            found = _SITES[host], "the site it links to"
        elif href == "/" or (host and not path):
            found = ("Home" if not host else host), "where it links to"
        elif last:
            found = last, "the page it links to"
        elif not host and not path and len(address.fragment) > 2 and _words(address.fragment).replace(" ", "").isalpha():
            found = _words(address.fragment), "the part of the page it links to"
    if not found:
        return _suggestion("", "its address doesn’t say where it goes", "Type where the link goes.",
                           attribute="aria-label", needsInput=True)
    return _suggestion(found[0][:80], found[1], f"Name the link “{found[0][:80]}”.", attribute="aria-label")


def button(item):
    found = _from_hints(item.get("hints"))
    if not found:
        return _suggestion("", "nothing on the page says what it does", "Type what the button does.",
                           attribute="aria-label", needsInput=True)
    return _suggestion(found[0][:80], found[1], f"Name the button “{found[0][:80]}”.", attribute="aria-label")


def language(audit):
    text = audit.get("sampleText") or ""
    locale = re.match(r"([a-z]{2,3})(?:[_-]([A-Za-z]{2}))?$", audit.get("locale") or "")
    if locale:
        code = locale[1] + (f"-{locale[2].upper()}" if locale[2] else "")
        return _suggestion(code, "the language named in the page’s own metadata", f"Set the language to “{code}”.", attribute="lang")
    letters = len(re.findall(r"[^\W\d_]", text))
    for code, pattern, name in _SCRIPTS:
        if letters and len(re.findall(pattern, text)) > letters * 0.3:
            return _suggestion(code, f"the writing, which looks like {name}", f"Set the language to “{code}” ({name}).", attribute="lang")
    tokens = re.findall(r"[^\W\d_]+", text.lower())
    scores = sorted(((sum(tokens.count(word) for word in words.split()), code, name)
                     for code, (name, words) in _WORDS.items()), reverse=True)
    best, second = scores[0][0], scores[1][0]
    if best >= 3 and best >= 2 * second or best == 2 and not second:
        _, code, name = scores[0]
        return _suggestion(code, f"the words on the page, which look like {name}", f"Set the language to “{code}” ({name}).", attribute="lang")
    return _suggestion("", "there isn’t enough text to tell", "Type the language code, such as en or hi.",
                       attribute="lang", needsInput=True)


def title(audit):
    headings = audit.get("headings") or []
    top = next((item for item in headings if item["tag"] == "h1"), headings[0] if headings else None)
    if not top:
        return _suggestion("", "the page has no heading to take it from", "Type a short title for the page.",
                           attribute="title", needsInput=True)
    site = audit.get("siteName")
    value = f"{top['text']} | {site}" if site and site not in top["text"] else top["text"]
    return _suggestion(value, "the page’s own heading", f"Call the page “{value}”.", attribute="title")


def main_heading(audit):
    headings = audit.get("headings") or []
    if not headings:
        summary = (f"Add a main heading (h1), for example “{audit['title'][:80]}”." if audit.get("title")
                   else "Add a main heading (h1) that says what the page is about.")
        return {"value": None, "basis": "the page has no headings", "summary": summary, "canApply": False}
    top = max(headings, key=lambda item: item["size"])
    return {"value": None, "basis": "it is the largest heading on the page", "canApply": False,
            "summary": f"Consider making “{top['text'][:80]}” the main heading (h1)."}


def _luminance(rgb):
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2])


def ratio(first, second):
    light, dark = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def passing_color(color, fixed, needed):
    """The closest shade of this color that reaches the needed contrast with a fixed second color.

    It stays on the same side: light stays lighter than the other color, and dark stays darker.
    """
    hue, lightness, saturation = rgb_to_hls(*(value / 255 for value in color))
    direction = 1 if _luminance(color) >= _luminance(fixed) else -1
    for step in range(1, 401):
        level = min(1, max(0, lightness + direction * step / 400))
        candidate = [round(value * 255) for value in hls_to_rgb(hue, level, saturation)]
        if ratio(candidate, fixed) >= needed:
            return candidate
        if level in (0, 1):
            return None
    return None


def contrast(item, capped=False):
    if "color" not in item:
        return None
    if item.get("opacity", 1) < 1:
        return {"value": None, "canApply": False, "basis": f"it is drawn at {item['opacity']:.0%} strength",
                "summary": "Make the text solid. It is partly see-through, which is what makes it faint."}
    text, background, needed = item["color"], item["background"], item["needed"]
    colors = {"current": _hex(text), "background": _hex(background), "group": f"{_hex(text)} on {_hex(background)}"}
    better = passing_color(text, background, needed)
    if better is not None:
        reached = int(ratio(better, background) * 100) / 100
        return _suggestion(_hex(better), f"the closest shade that passes on {_hex(background)}",
                           f"Change the text color from {_hex(text)} to {_hex(better)}, which is {reached:g}:1.",
                           attribute="color", **colors, **({"canApply": False} if capped else {}))
    # The text can't go any lighter or darker, like white on a mid blue, so move the background instead.
    better = passing_color(background, text, needed)
    if better is None:
        return {"value": None, "canApply": False, "basis": "no shade of either color is enough on its own",
                "summary": "Change both the text color and the background."}
    reached = int(ratio(better, text) * 100) / 100
    usable = item.get("ownBackground") and not capped
    return _suggestion(_hex(better), f"the closest shade that passes behind {_hex(text)} text",
                       f"Keep the text {_hex(text)} and change the background from {_hex(background)} to {_hex(better)}, which is {reached:g}:1.",
                       attribute="background-color", **colors, **({} if usable else {"canApply": False}))


_CHECKS = {
    "alt": lambda value: len(value) <= 300,
    "aria-label": lambda value: 0 < len(value) <= 120,
    "title": lambda value: 0 < len(value) <= 200,
    "lang": lambda value: re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", value),
    "color": lambda value: re.fullmatch(r"#[0-9a-fA-F]{6}", value),
    "background-color": lambda value: re.fullmatch(r"#[0-9a-fA-F]{6}", value),
}


def clean_choice(suggestion, value):
    """The person's value, or None when it can't safely be written into the page."""
    if not suggestion or not suggestion.get("canApply") or not isinstance(value, str):
        return None
    value = " ".join(value.split())
    if re.search(r"[\x00-\x1f\x7f]", value) or not _CHECKS[suggestion["attribute"]](value):
        return None
    return value
