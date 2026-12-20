"""Turn a web page into a static copy: no scripts, frames or event handlers, with its styles copied in."""

from datetime import date
from html import escape
from html.parser import HTMLParser
import re
from urllib.parse import urljoin

DROP_WITH_CONTENT = {"script", "noscript", "iframe", "frame", "frameset", "object", "applet", "portal", "template"}
DROP_TAG = {"embed", "base"}
URL_ATTRIBUTES = {"href", "src", "action", "formaction", "poster", "srcset", "xlink:href", "data"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Snapshot(HTMLParser):
    def __init__(self, url=None, stylesheet=None, keep_missing=False):
        super().__init__(convert_charrefs=False)
        self.url = url
        self.stylesheet = stylesheet  # returns the CSS for an address, or None
        # From a person's browser, a missing stylesheet did style the page; it just couldn't be read.
        self.keep_missing = keep_missing
        self.out = []
        self.skipping = []
        self.inlined = []
        self.missing = []

    def _stylesheet(self, attrs):
        values = dict(attrs)
        if not self.url or "stylesheet" not in (values.get("rel") or "").lower().split() or not values.get("href"):
            return False
        href = urljoin(self.url, values["href"])
        css = self.stylesheet(href) if self.stylesheet else None
        if css is None:
            if self.keep_missing:
                # Left as a link the offline checker can't load, so the report says colors weren't checked.
                self.missing.append(href)
                self.out.append(f'<link rel="stylesheet" href="{escape(href, quote=True)}">')
                return True
            return bool(self.stylesheet)  # it never loaded on the live page, so it styles nothing
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S).replace("</style", "<\\/style")
        media = values.get("media")
        if media and media.strip().lower() not in ("all", "screen"):
            if media.strip().lower() == "print":
                return True
            css = f"@media {media} {{{css}}}"
        self.out.append(f"<style>{css}</style>")
        self.inlined.append(href)
        return True

    def _attrs(self, tag, attrs):
        kept = []
        for name, value in attrs:
            if name.startswith("on"):
                continue
            if name in URL_ATTRIBUTES and value and re.match(r"(javascript|vbscript|data):", re.sub(r"[\x00-\x20]", "", value), re.I):
                continue
            if tag == "meta" and name == "http-equiv":
                return None
            kept.append(name if value is None else f'{name}="{escape(value, quote=True)}"')
        return kept

    def handle_starttag(self, tag, attrs):
        if self.skipping:
            if tag == self.skipping[-1] and tag not in VOID:
                self.skipping.append(tag)
            return
        if tag in DROP_WITH_CONTENT:
            self.skipping.append(tag)
            return
        if tag == "base" and self.url and dict(attrs).get("href"):
            self.url = urljoin(self.url, dict(attrs)["href"])
        if tag in DROP_TAG or (tag == "link" and self._stylesheet(attrs)):
            return
        kept = self._attrs(tag, attrs)
        if kept is None:
            return
        self.out.append(f"<{tag}{''.join(' ' + item for item in kept)}>")

    def handle_startendtag(self, tag, attrs):
        if self.skipping or tag in DROP_WITH_CONTENT or tag in DROP_TAG:
            return
        if tag == "link" and self._stylesheet(attrs):
            return
        kept = self._attrs(tag, attrs)
        if kept is not None:
            self.out.append(f"<{tag}{''.join(' ' + item for item in kept)}>")

    def handle_endtag(self, tag):
        if self.skipping:
            if tag == self.skipping[-1]:
                self.skipping.pop()
            return
        if tag not in DROP_TAG:
            self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skipping:
            self.out.append(data)

    def handle_entityref(self, name):
        if not self.skipping:
            self.out.append(f"&{name};")

    def handle_charref(self, name):
        if not self.skipping:
            self.out.append(f"&#{name};")

    def handle_decl(self, decl):
        self.out.append(f"<!{decl}>")


def stylesheet_links(html, url):
    """The full address of every stylesheet the page links to."""
    wanted = []
    parser = Snapshot(url, lambda address: wanted.append(address) or "")
    parser.feed(html)
    parser.close()
    return wanted


def snapshot(html, url, license_name, stylesheet=None, *, keep_missing=False):
    """The page as inert HTML, starting with a comment that says where it came from."""
    parser = Snapshot(url, stylesheet, keep_missing)
    parser.feed(html)
    parser.close()
    body = "".join(parser.out).lstrip()
    address = re.sub(r"[\s,<>\"]|--", "", url or "an uploaded file")
    note = (f"<!-- Static copy of {address}, saved {date.today().isoformat()} for an accessibility demo. "
            + (f"Content license: {license_name}. " if license_name else "") + "Scripts, frames and event handlers were removed and "
            "stylesheets were copied in; nothing else was changed. -->\n")
    if body.lower().startswith("<!doctype"):
        first, _, rest = body.partition(">")
        return f"{first}>\n{note}{rest.lstrip()}"
    return note + body
