"""Import small, inert HTML reproductions into the local case library."""

from contextlib import closing
from datetime import date
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

from .snapshot import snapshot

MAX_HTML_BYTES = 48 * 1024
_TAGS = set("""html head title body main nav header footer article section aside div span p
h1 h2 h3 h4 h5 h6 form label input select option textarea button output fieldset legend
ul ol li a strong em b i small code pre br hr table tr td th tbody thead caption
svg path circle rect line g style meta""".split())
_ATTRIBUTES = set("""class id lang dir role tabindex title type name value placeholder for required
disabled hidden checked selected novalidate readonly multiple width height viewbox d fill
stroke cx cy r x y x1 x2 y1 y2 scope colspan rowspan href charset""".split())
_TEXT_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
# Permit static typography only. Downloaded repairs must stay inert when opened outside the workbench.
_STYLE = re.compile(r"[.#a-zA-Z0-9_ ,\-]+\{([^{}]*)\}")
_DECLARATION = re.compile(r"(font-size|font-weight|line-height|margin-block|text-align)\s*:\s*[a-zA-Z0-9 .%\-]+")


def _static_style(text):
    rule = _STYLE.fullmatch(text.strip())
    if not rule:
        return False
    declarations = [part.strip() for part in rule[1].split(";") if part.strip()]
    return bool(declarations) and all(_DECLARATION.fullmatch(part) for part in declarations)


class _InertMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.styles = False
        self.tags = 0

    def handle_starttag(self, tag, attrs):
        self.tags += 1
        if self.tags > 1000 or tag not in _TAGS:
            raise ValueError("Use a small static HTML excerpt containing ordinary layout and form elements.")
        if len(attrs) != len(dict(attrs)):
            raise ValueError("Remove duplicate HTML attributes before importing.")
        for name, value in attrs:
            if name not in _ATTRIBUTES and not name.startswith(("aria-", "data-")):
                raise ValueError(f"Remove the unsupported {name[:40]} attribute from the excerpt.")
            if name == "href" and not re.fullmatch(r"#[\w.:-]*", value or ""):
                raise ValueError("Only same-document fragment links are supported in imported excerpts.")
            if name in {"fill", "stroke"} and not re.fullmatch(r"none|currentColor|#[0-9A-Fa-f]{3,8}|[a-zA-Z]{1,20}", value or ""):
                raise ValueError("Use solid colors in SVG excerpts.")
        self.styles = tag == "style"

    def handle_endtag(self, tag):
        if tag == "style":
            self.styles = False

    def handle_data(self, text):
        if self.styles and text.strip() and not _static_style(text):
            raise ValueError("Imported styles support a single static typography rule. Remove other CSS.")

    def handle_decl(self, decl):
        if decl.lower().strip() != "doctype html":
            raise ValueError("Only the standard HTML doctype is supported.")


MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_PAGE_TAGS = 20_000
_ACTIVE_TAGS = {"script", "iframe", "frame", "frameset", "object", "embed", "applet", "base", "portal"}
_URL_ATTRIBUTES = {"href", "src", "action", "formaction", "poster", "srcset", "xlink:href"}


# A picture written into the page is data, not code. SVG is left out: it can carry scripts.
_INLINE_PICTURE = re.compile(r"\s*data:image/(png|gif|jpeg|webp|avif);", re.IGNORECASE)


class ActiveContent(ValueError):
    """The page contains code. It can be reported on as a cleaned copy, but not edited."""


class _PageMarkup(HTMLParser):
    """A whole page to check. Styles and images are fine; anything that runs code is not."""

    def __init__(self):
        super().__init__()
        self.tags = 0

    def handle_starttag(self, tag, attrs):
        self.tags += 1
        if self.tags > MAX_PAGE_TAGS:
            raise ValueError("The page is too large to check. Try a single page of at most 20,000 elements.")
        if tag in _ACTIVE_TAGS:
            raise ActiveContent(f"Remove the <{tag}> element. Landmark checks pages without running their code.")
        if tag == "meta" and any(name == "http-equiv" for name, _ in attrs):
            raise ActiveContent("Remove the http-equiv meta tag before checking the page.")
        for name, value in attrs:
            if name.startswith("on"):
                raise ActiveContent(f"Remove the {name[:40]} event handler. Landmark checks pages without running their code.")
            if name in _URL_ATTRIBUTES and re.match(r"\s*(javascript|vbscript|data):", value or "", re.IGNORECASE) \
                    and not (tag in ("img", "source") and name in ("src", "srcset") and _INLINE_PICTURE.match(value)):
                raise ActiveContent("Remove javascript: and data: links before checking the page.")


def _required_text(payload, field, limit):
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip() or len(value) > limit or _TEXT_CONTROL.search(value):
        raise ValueError(f"Supply a valid {field} of up to {limit} characters.")
    return value.strip()


class Library:
    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = directory / "cases.sqlite3"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, entry TEXT NOT NULL)")

    def list(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [json.loads(data) for data, in db.execute("SELECT entry FROM cases ORDER BY rowid")]

    def add(self, payload):
        if not isinstance(payload, dict) or set(payload) != {"title", "filename", "report", "html"}:
            raise ValueError("Supply a title, report, filename and HTML excerpt.")
        title = _required_text(payload, "title", 120)
        report = _required_text(payload, "report", 2000)
        if len(report.encode("utf-8")) > 4000:
            raise ValueError("The report must fit within 4,000 UTF-8 bytes.")
        filename = _required_text(payload, "filename", 120)
        if not re.fullmatch(r"[\w][\w .-]*\.html?", filename, re.IGNORECASE):
            raise ValueError("Select an .html or .htm file with a plain filename.")
        html = payload["html"]
        if not isinstance(html, str) or not html.strip() or len(html.encode("utf-8")) > MAX_HTML_BYTES:
            raise ValueError("Select a nonempty HTML excerpt of at most 48 KiB.")
        parser = _InertMarkup()
        try:
            parser.feed(html)
            parser.close()
        except AssertionError as exc:
            raise ValueError("Select a well-formed static HTML excerpt.") from exc
        if not parser.tags:
            raise ValueError("The excerpt must contain HTML elements.")
        key = sha256(json.dumps([title, filename, report, html]).encode()).hexdigest()
        entry = {"id": "local-" + key[:24], "kind": "local", "title": title, "report": report,
                 "sourcePath": filename, "sourceRevision": sha256(html.encode()).hexdigest(),
                 "component": "Local HTML", "pr": None, "url": None, "html": html}
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR IGNORE INTO cases VALUES (?, ?)", (entry["id"], json.dumps(entry)))
        return entry

    def add_page(self, payload):
        """Save a whole page to check without a bug report."""
        if not isinstance(payload, dict) or set(payload) != {"title", "filename", "html"}:
            raise ValueError("Supply a title, a filename and the page's HTML.")
        title = _required_text(payload, "title", 120)
        filename = _required_text(payload, "filename", 120)
        if not re.fullmatch(r"[\w][\w .-]*\.html?", filename, re.IGNORECASE):
            raise ValueError("Use an .html or .htm file with a plain filename.")
        html = payload["html"]
        if not isinstance(html, str) or not html.strip() or len(html.encode("utf-8")) > MAX_PAGE_BYTES:
            raise ValueError("Paste or select a page of at most 5 MB.")
        parser = _PageMarkup()
        try:
            parser.feed(html)
            parser.close()
        except AssertionError as exc:
            raise ValueError("Select a well-formed HTML page.") from exc
        if not parser.tags:
            raise ValueError("The page must contain HTML elements.")
        return self._save_page(title, filename, html)

    def add_site(self, html, *, url, title):
        """Save a live site's page as it was fetched. It can be reported on but never edited."""
        parser = _PageMarkup()
        parser.feed(html)
        parser.close()
        if len(html.encode("utf-8")) > MAX_PAGE_BYTES:
            raise ValueError("The page is larger than 5 MB, which is more than Landmark checks.")
        host = re.sub(r"[^\w.-]", "", urlsplit(url).hostname or "site")[:80]
        return self._save_page(_TEXT_CONTROL.sub("", title).strip()[:120] or host, f"{host}.html", html,
                               kind="site", component="Live website", reportOnly=True, savedFrom=url,
                               savedOn=date.today().isoformat())

    def add_copy(self, payload):
        """Save a page that contains code as a cleaned copy. It can be reported on but never edited,
        because the fixed file would be missing the page's own scripts."""
        html = snapshot(payload["html"], None, None)
        parser = _PageMarkup()
        parser.feed(html)
        parser.close()
        return self._save_page(payload["title"].strip(), payload["filename"].strip(), html, kind="site",
                               component="Saved web page", reportOnly=True)

    def _save_page(self, title, filename, html, *, kind="page", component="Your page", **extra):
        report = "Landmark checked this page on its own, without a bug report."
        key = sha256(json.dumps([kind, title, filename, html]).encode()).hexdigest()
        entry = {"id": f"{kind}-" + key[:24], "kind": kind, "title": title, "report": report,
                 "sourcePath": filename, "sourceRevision": sha256(html.encode()).hexdigest(),
                 "component": component, "pr": None, "url": None, "html": html, **extra}
        # A copy made by scripts/snapshot_page.py names the page it came from in its first comment.
        origin = re.match(r"\s*(?:<!doctype html>\s*)?<!-- Static copy of (https?://[^\s,<>\"]+), saved (\d{4}-\d{2}-\d{2})",
                          html[:1000], re.IGNORECASE)
        if origin and kind == "page":
            entry["savedFrom"], entry["savedOn"] = origin.group(1), origin.group(2)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR IGNORE INTO cases VALUES (?, ?)", (entry["id"], json.dumps(entry)))
        return entry
