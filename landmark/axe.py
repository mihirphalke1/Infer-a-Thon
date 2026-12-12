"""A second opinion from axe-core, the open-source checker by Deque that most teams already use.

axe-core 4.10.3 is bundled unchanged under its own licence (vendor/axe-LICENSE, MPL 2.0). It runs on
the same page in its own offline browser context. The page's own scripts stay blocked.
"""

from functools import cache
from pathlib import Path

from .browser import _HEADERS, launch, open_fixture

VERSION = "4.10.3"
TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]
_SCRIPT = Path(__file__).parent / "vendor" / "axe.min.js"
# axe needs timers, which the usual "sandbox" rule would switch off. Scripts in the page stay blocked.
_PAGE_HEADERS = {**_HEADERS, "Content-Security-Policy": (
    "default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'")}
_RUN = """async (tags) => {
    const found = await axe.run(document, {runOnly: {type: 'tag', values: tags}, resultTypes: ['violations', 'incomplete']});
    const brief = items => items.map(item => ({
        id: item.id, impact: item.impact, help: item.help, helpUrl: item.helpUrl, count: item.nodes.length,
        examples: item.nodes.slice(0, 3).map(node => node.html.slice(0, 160))}));
    return {violations: brief(found.violations), incomplete: brief(found.incomplete)};
}"""


@cache
def _library():
    return _SCRIPT.read_text(encoding="utf-8")


def check(source):
    """axe's findings for a page, or None when axe could not run."""
    from playwright.sync_api import Error, sync_playwright
    try:
        with sync_playwright() as playwright:
            browser = launch(playwright)
            try:
                return check_in(browser, source)
            finally:
                browser.close()
    except (Error, OSError):
        return None


def check_in(browser, source):
    context = browser.new_context(offline=True, service_workers="block")
    try:
        page = open_fixture(context, source, _PAGE_HEADERS)
        page.evaluate(_library())
        return {"version": VERSION, **page.evaluate(_RUN, TAGS)}
    finally:
        context.close()


def compare(before, after):
    """A check that passes only when no axe rule reports more problems than it did before the fix."""
    label = "axe finds nothing new"
    if after is None:
        return {"label": label, "passed": False, "detail": "axe could not recheck the fixed page."}
    old = {item["id"]: item["count"] for item in before["violations"]}
    worse = [item["id"] for item in after["violations"] if item["count"] > old.get(item["id"], 0)]
    was, now = sum(old.values()), sum(item["count"] for item in after["violations"])
    return {"label": label, "passed": not worse,
            "detail": f"axe-core counted {was} problem{'s' if was != 1 else ''} before and {now} after."
                      + (f" Worse: {', '.join(worse)}." if worse else "")}
