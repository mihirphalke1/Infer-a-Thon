"""Bounded source edits for the reviewable accessibility playbooks."""

from dataclasses import dataclass, field
from html import escape
from html.parser import HTMLParser
import re


_VOID = set("area base br col embed hr img input link meta param source track wbr".split())
_TAG = re.compile(r"</?([\w:-]+)")
_ATTRIBUTE = re.compile(
    r'''\s+(?P<name>[^\s=/>]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?'''
)


@dataclass(eq=False)
class Element:
    tag: str
    start: int
    opening: str
    attrs: dict
    parent: 'Element | None'
    children: list = field(default_factory=list)
    closing: int | None = None

    def has_classes(self, *names):
        return set(names).issubset((self.attrs.get("class") or "").split())

    def inside(self, ancestor):
        element = self.parent
        while element is not None:
            if element is ancestor:
                return True
            element = element.parent
        return False


class Markup(HTMLParser):
    """Exact element positions. Strict by default: any unclosed or stray tag marks the markup invalid.

    With lenient=True, an end tag closes any elements left open inside it, the way browsers treat
    implied end tags, so element positions and nesting stay usable on real-world pages.
    """

    def __init__(self, source, lenient=False):
        super().__init__(convert_charrefs=True)
        self.lenient = lenient
        self.lines = [0, *(match.end() for match in re.finditer("\n", source))]
        self.elements = []
        self.stack = []
        self.valid = True
        self.feed(source)
        self.close()
        self.valid = self.valid and not self.stack

    def source_position(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def add_element(self, tag, attrs):
        attributes = dict(attrs)
        if len(attributes) != len(attrs):
            self.valid = False
        parent = self.stack[-1] if self.stack else None
        element = Element(tag, self.source_position(), self.get_starttag_text(), attributes, parent)
        self.elements.append(element)
        if parent is not None:
            parent.children.append(element)
        return element

    def handle_starttag(self, tag, attrs):
        element = self.add_element(tag, attrs)
        if tag not in _VOID:
            self.stack.append(element)

    def handle_startendtag(self, tag, attrs):
        self.add_element(tag, attrs)
        if tag not in _VOID and all(element.tag != "svg" for element in self.stack):
            self.valid = False

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1].tag != tag:
            self.valid = False
            if not (self.lenient and any(element.tag == tag for element in self.stack)):
                return
            while self.stack[-1].tag != tag:
                self.stack.pop()
        self.stack.pop().closing = self.source_position()


def _set_attribute(element, name, value):
    replacement = f' {name}="{escape(value, quote=True)}"' if value is not None else ""
    if name not in element.attrs:
        at = element.start + len(element.opening) - 1
        return at, at, replacement

    position = _TAG.match(element.opening).end()
    while match := _ATTRIBUTE.match(element.opening, position):
        if match["name"].lower() == name:
            return element.start + match.start(), element.start + match.end(), replacement
        position = match.end()
    raise ValueError("Attribute location differs from parsed markup")


def _replace_tag(source, position, replacement):
    match = _TAG.match(source, position)
    if match is None:
        raise ValueError("Tag location differs from parsed markup")
    return match.start(1), match.end(1), replacement


def _apply(source, *edits):
    for start, end, replacement in sorted(edits, reverse=True):
        source = source[:start] + replacement + source[end:]
    return source


def _heading(source, elements):
    mains = [element for element in elements if element.tag == "main"]
    if len(mains) != 1 or any(element.tag == "h1" for element in elements):
        return None
    content = [element for element in elements if element.inside(mains[0])]
    headings = [element for element in content if element.tag == "h2"]
    if len(headings) != 1 or not any(element.tag == "form" for element in content):
        return None
    title = headings[0]
    # Every form must follow the title, so the title introduces the page's forms
    # (a checkout often has a small promo-code form beside the main one).
    forms = [node for node in content if node.tag == "form"]
    if not forms or any(form.start <= title.start for form in forms):
        return None
    # A title may be wrapped in a neutral layout container or an introductory header.
    # Prior substantive content or a nested landmark makes its relationship ambiguous.
    preceding = [node for node in content if node.start < title.start]
    for node in preceding:
        if node.tag in {"div", "header"} and "role" not in node.attrs and title.inside(node):
            continue
        if node.tag == "img" and node.attrs.get("alt") == "":
            continue
        return None
    if title.closing is None or "role" in title.attrs or "aria-level" in title.attrs:
        return None
    edits = [_replace_tag(source, title.start, "h1"), _replace_tag(source, title.closing, "h1")]
    if not title.has_classes("h2"):
        classes = f'{title.attrs.get("class") or ""} h2'.strip()
        edits.append(_set_attribute(title, "class", classes))
    return _apply(source, *edits)


def _current(source, elements):
    current = [element for element in elements if element.attrs.get("aria-current") == "page"]
    if len(current) != 1:
        return None
    owner = current[0]
    if owner.tag != "li" or not owner.has_classes("page-item", "active"):
        return None
    links = [element for element in elements if element.tag == "a" and element.inside(owner)]
    if len(links) != 1 or links[0].parent is not owner or not links[0].attrs.get("href"):
        return None
    link = links[0]
    if any(name in link.attrs for name in ("role", "aria-current", "aria-disabled")):
        return None
    return _apply(source, _set_attribute(owner, "aria-current", None),
                  _set_attribute(link, "aria-current", "page"))


def _disabled(source, elements):
    tabs = [element for element in elements if element.tag == "a"
            and element.attrs.get("role") == "tab" and element.has_classes("nav-link", "disabled")]
    if len(tabs) != 1:
        return None
    tab = tabs[0]
    if "aria-disabled" in tab.attrs or "disabled" in tab.attrs or not tab.attrs.get("href"):
        return None
    return _apply(source, _set_attribute(tab, "aria-disabled", "true"))


def propose_repairs(source):
    """Return exact source candidates. Invalid or unbounded markup yields no edits."""
    try:
        markup = Markup(source)
        if not markup.valid:
            return {}
        candidates = {}
        for name, repair in (("heading", _heading), ("current", _current), ("disabled", _disabled)):
            patched = repair(source, markup.elements)
            if patched is not None:
                candidates[name] = patched
        return candidates
    except (ValueError, AssertionError):
        return {}
