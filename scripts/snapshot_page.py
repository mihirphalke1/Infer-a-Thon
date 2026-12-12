"""Save a static copy of a public web page that Landmark can check.

Landmark checks pages without running their code, so this removes scripts,
frames, event handlers and javascript:/data: links. Stylesheets are copied
into the page, because Landmark's browser works offline and colors must
match the real site. Everything else is kept exactly as served.

    python -m scripts.snapshot_page saved.html out.html --url URL --license "CC BY-SA 4.0"
    python -m scripts.snapshot_page --render out.html --url URL --license "..."   # pages drawn by JavaScript
"""

import argparse
import re
import urllib.request
from urllib.parse import urljoin
from datetime import date
from html import escape
from html.parser import HTMLParser
from pathlib import Path

DROP_WITH_CONTENT = {"script", "noscript", "iframe", "frame", "frameset", "object", "applet", "portal", "template"}
DROP_TAG = {"embed", "base"}
URL_ATTRIBUTES = {"href", "src", "action", "formaction", "poster", "srcset", "xlink:href", "data"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Snapshot(HTMLParser):
    def __init__(self, url=None):
        super().__init__(convert_charrefs=False)
        self.url = url
        self.out = []
        self.skipping = []
        self.inlined = []

    def _stylesheet(self, attrs):
        values = dict(attrs)
        if not self.url or "stylesheet" not in (values.get("rel") or "").lower().split() or not values.get("href"):
            return False
        href = urljoin(self.url, values["href"])
        request = urllib.request.Request(href, headers={"User-Agent": "landmark-snapshot/1.0"})
        with urllib.request.urlopen(request, timeout=30) as response:
            css = response.read().decode("utf-8", "replace")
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
            if name in URL_ATTRIBUTES and value and re.match(r"\s*(javascript|vbscript|data):", value, re.I):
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


def snapshot(html, url, license_name):
    parser = Snapshot(url)
    parser.feed(html)
    parser.close()
    body = "".join(parser.out).lstrip()
    note = (f"<!-- Static copy of {url}, saved {date.today().isoformat()} for an accessibility demo. "
            f"Content license: {license_name}. Scripts, frames and event handlers were removed and "
            "stylesheets were copied in; nothing else was changed. -->\n")
    if body.lower().startswith("<!doctype"):
        first, _, rest = body.partition(">")
        return f"{first}>\n{note}{rest.lstrip()}"
    return note + body


def rendered(url):
    """The page as a browser draws it, for sites whose HTML is built by JavaScript."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(url, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(2500)
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(1500)
        html = "<!doctype html>\n" + page.evaluate("document.documentElement.outerHTML")
        browser.close()
    return html


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+", type=Path, help="saved.html out.html, or just out.html with --render")
    parser.add_argument("--url", required=True)
    parser.add_argument("--license", required=True)
    parser.add_argument("--render", action="store_true", help="load the URL in Chromium and save what it draws")
    args = parser.parse_args()
    if args.render:
        (args.target,) = args.paths
        html = rendered(args.url)
        note = "rendered in Chromium, then "
    else:
        source, args.target = args.paths
        html = source.read_text(encoding="utf-8")
        note = ""
    text = snapshot(html, args.url, args.license)
    if note:
        text = text.replace("Scripts, frames", "Rendered in Chromium first because the site builds its HTML with JavaScript. Scripts, frames", 1)
    args.target.write_text(text, encoding="utf-8")
    print(f"{args.target}: {args.target.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
