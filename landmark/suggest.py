"""Draft a recommended fix for each problem that needs a person.

Every suggestion is built from evidence already on the page (a caption, an icon's name, a
tooltip, a link's address, the measured colors) and says what it was based on. No model writes
these drafts. Drafts that rest on weak evidence, such as a file name,
carry ``check`` and are left out of "choose every ready suggestion". A suggestion never becomes an edit until a person accepts it, and an accepted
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
    "wishlist": "Wishlist", "cart": "Shopping cart", "basket": "Shopping basket", "bag": "Shopping bag",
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
    "discord": "Discord", "mastodon": "Mastodon", "rss": "RSS feed", "slack": "Slack",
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


_FILE_NOISE = {"icon", "icons", "img", "image", "top", "bottom", "left", "right", "desktop", "mobile", "copy", "final",
               "new", "v1", "v2", "web", "banner", "thumb", "svg", "png"}
# A link named after one of these says nothing about where it goes.
_VAGUE_PAGES = {"all", "index", "default", "view", "detail", "details", "item", "page", "pages", "products", "collections", "shop"}


def _page_words(address):
    """The last part of a link's address as words. Numbers stay, because "Mystery box 2027" needs its year."""
    if address.query or not (last := address.path.rstrip("/").rsplit("/", 1)[-1]):
        return ""
    last = re.sub(r"\.(html?|php|aspx?)$", "", unquote(last), flags=re.I)
    words = _words(last)
    if words.lower() in _VAGUE_PAGES or re.search(r"\d.*[a-z].*\d|[a-z]\d[a-z]|\d{5,}", last, re.I) or len(words) < 3:
        return ""
    return words if max(map(len, words.split())) <= 18 and re.search(r"[aeiouy]", words, re.I) else ""


def _field_words(name):
    """A field's code name as words, or nothing when it is written for a machine, like filter.v.m.color."""
    if "." in name or re.search(r"\d", name) or len(re.split(r"[\s_\-\[\]]+", name.strip("[]"))) > 4:
        return ""
    return _words(re.sub(r"[_-]?(select|input|field|text|box)$", "", name, flags=re.I))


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
    parts = [part for part in parts if not part.isdigit() and part.lower() not in _FILE_NOISE]
    words = _words(" ".join(parts))
    return words if len(words) >= 3 and re.search(r"[aeiouy]", words, re.I) else ""


def _icon_name(text):
    for token in re.split(r"[\s#/]+", text.lower()):
        token = re.sub(r"\.(svg|png|gif|webp|jpe?g)$", "", token)
        token = re.sub(r"^(fa|fab|fas|far|bi|ti|mdi|icon|ico|glyphicon|lucide|feather|ph|ri|i|btn|navbar)[-_]+", "", token)
        if token in _ICONS:
            return _ICONS[token]
        parts = re.split(r"[-_]+", token)
        # "chevron-left" points somewhere but does not say what it does, so arrows are never guessed.
        if len(parts) <= 5 and not {"left", "right", "up", "down"} & set(parts):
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


_CODE_NAME = "the field’s name in the code"


def _hint_name(hint):
    """A field's name from its hint text: “Enter your email here” is the Email field."""
    words = " ".join((hint or "").split())
    words = re.sub(r"^(please\s+)?(enter|type|add|write|input|provide|fill in|choose|select)\s+(in\s+)?(your|the|a|an)?\s*(valid\s+)?", "", words, flags=re.I)
    words = re.sub(r"\s+(here|below|now)\s*[.…]*$", "", words, flags=re.I).strip(" .…")
    words = re.sub(r"^e-?mail( address)?$", "Email", words, flags=re.I)
    return words[:1].upper() + words[1:] if words else ""


def label(field, neighbour=None):
    kind = (field.get("type") or "").lower()
    choice = kind in ("checkbox", "radio")
    for value, basis in ((neighbour, "the visible text beside it"), (field.get("nearby"), "the visible text beside it"),
                         (None if choice else _hint_name(field.get("placeholder")), "its hint text"),
                         (_field_words(field.get("name") or ""), _CODE_NAME),
                         ({"email": "Email address", "password": "Password", "search": "Search", "tel": "Phone number"}.get(kind),
                          "the type of field")):
        value = " ".join((value or "").split()).strip(" *:…")
        if len(value) > 1 and len(value) <= 80 and re.search(r"[^\W\d_]{2}", value):
            return _suggestion(value, basis, f"Name the field “{value}”.", attribute="aria-label",
                               **({"check": True} if basis == _CODE_NAME else {}))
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
                           f"Describe it as “{words}”.", attribute="alt", check=True)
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
        last = _page_words(address)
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


# Icon names that are actions on one thing, worded so the thing can go in the name.
_ACTIONS = [(r"wish ?list", "Add {} to wishlist"), (r"favou?rite|heart|\blike\b", "Add {} to favourites"),
            (r"\b(add to )?(cart|basket|bag)\b", "Add {} to cart"), (r"\bshare\b", "Share {}"),
            (r"\b(delete|remove|trash|bin)\b", "Remove {}"), (r"\bedit\b", "Edit {}")]


def button(item, repeated=False):
    """Name a button from its icon. When several buttons would get the same name, each also says which card it is in."""
    found = _from_hints(item.get("hints"))
    if not found:
        return _suggestion("", "nothing on the page says what it does", "Type what the button does.",
                           attribute="aria-label", needsInput=True)
    name, basis = found[0][:80], found[1]
    context = item.get("context") or ""
    if repeated and context and context.lower() not in name.lower():
        wording = next((wording for words, wording in _ACTIONS if re.search(words, name, re.IGNORECASE)), None)
        name = (wording.replace("{}", context) if wording else f"{name}: {context}")[:120]
        basis = f"{basis}, and the heading of the card it sits in"
    return _suggestion(name, basis, f"Name the button “{name}”.", attribute="aria-label")


def label_in_name(item):
    """Put the words people see at the start of the name, so voice control can find the control."""
    seen, name = item["seen"], item.get("name") or ""
    words = re.findall(r"\w+", name.lower())
    if seen.lower() in name.lower() or name.lower() in seen.lower() or (words and words[0] in seen.lower().split()):
        value = seen if len(seen) >= len(name) else name  # one already says what the other says
    elif len(re.findall(r"[^\W\d_]", seen)) < 3:
        value = f"{name} {seen}"  # a short tag such as “.us” beside a logo belongs after the name
    else:
        value = f"{seen}, {name}"
    value = value[:120]
    found = _suggestion(value, "the words shown on the control",
                        f"Name it “{value}”, " + ("so it starts with the words on screen." if value.startswith(seen)
                                                 else "so it includes the words on screen."),
                        attribute="aria-label")
    if item.get("labelledby"):  # aria-labelledby wins over aria-label, so the fix is in the text it points to
        found["canApply"] = False
        found["summary"] = f"Make the text it’s labelled by start with “{seen[:80]}”."
    return found


def same_link(item):
    """Tell links with the same words apart with the heading they sit under."""
    name, context = item["name"], item.get("context") or ""
    if not context or context.lower() in name.lower():
        return _suggestion("", "nothing nearby tells these links apart", f"Type what this “{name}” link is about.",
                           attribute="aria-label", needsInput=True)
    value = f"{name}: {context}"[:120]
    if item.get("contextFrom") == "before":  # the last heading before it, which may be about something else
        return _suggestion(value, "the last heading before the link", f"Name it “{value}”, if that heading is what it’s about.",
                           attribute="aria-label", check=True)
    return _suggestion(value, "the heading the link sits under", f"Name it “{value}”.", attribute="aria-label")


def language_part(item):
    names = {code: name for code, _, name in _SCRIPTS}
    code = item.get("code") or ""
    name = names.get(code, item.get("script", ""))
    if item.get("script") == "Latin" or not code:
        return _suggestion("", "its letters don’t say which language it is", "Type the language code, such as en or es.",
                           attribute="lang", needsInput=True)
    return _suggestion(code, f"its writing, which looks like {name}", f"Mark it as “{code}” ({name}).",
                       attribute="lang", check=code in ("hi", "zh", "ar", "ru"))


def wrong_language(audit):
    """The language the words are really in, when it clearly isn't the one the page declares. Else None."""
    declared = (audit.get("lang") or "").lower().split("-")[0]
    text = audit.get("sampleText") or ""
    if not declared or len(text) < 200:
        return None
    letters = len(re.findall(r"[^\W\d_]", text))
    for code, pattern, name in _SCRIPTS:
        if letters and len(re.findall(pattern, text)) > letters * 0.6:
            same = declared == code or (code == "hi" and declared in ("mr", "ne", "sa")) or (code == "zh" and declared == "ja") \
                or (code == "ru" and declared in ("uk", "bg", "sr", "be", "kk")) or (code == "ar" and declared in ("fa", "ur"))
            return None if same else (code, name)
    if declared not in _WORDS or len(re.findall(r"[a-zA-Z]", text)) < letters * 0.8:
        return None
    tokens = re.findall(r"[^\W\d_]+", text.lower())
    scores = {code: sum(tokens.count(word) for word in words.split()) for code, (_, words) in _WORDS.items()}
    best = max(scores, key=scores.get)
    if best != declared and scores[best] >= 12 and scores[best] >= 4 * max(scores[declared], 1):
        return best, _WORDS[best][0]
    return None


def language(audit, *, trust_metadata=True):
    text = audit.get("sampleText") or ""
    locale = re.match(r"([a-z]{2,3})(?:[_-]([A-Za-z]{2}))?$", audit.get("locale") or "")
    if locale and trust_metadata:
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
    # A heading in a menu or footer, or one only screen readers get, is never the page's title.
    headings = [item for item in audit.get("headings") or [] if not item.get("aside") and not item.get("hidden")]
    headings = [item for item in headings if item.get("inMain")] or headings
    if not headings:
        summary = (f"Add a main heading (h1), for example “{audit['title'][:80]}”." if audit.get("title")
                   else "Add a main heading (h1) that says what the page is about.")
        return {"value": None, "basis": "the page has no heading outside its menus", "summary": summary, "canApply": False}
    ordered = sorted(headings, key=lambda item: -item["size"])
    top = ordered[0]
    found = {"value": None, "basis": "it is the largest heading in the page’s content", "canApply": False,
             "summary": f"Consider making “{top['text'][:80]}” the main heading (h1)."}
    candidates = list(dict.fromkeys(item["text"][:120] for item in ordered))[:12]
    if audit.get("title") and len(candidates) > 1:
        found["choose"] = {"title": audit["title"][:200], "candidates": candidates}  # SIE picks from these (truth.main_title)
    return found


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
