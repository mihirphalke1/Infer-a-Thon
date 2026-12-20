"""How much of a React page traces back to the source line that wrote it.

Build the app with the landmark-stamp Vite plugin and serve the production build (vite build, then
vite preview), so dev-only tools aren't counted. Then run:

    .venv/bin/python experiments/stamp/measure.py --base http://localhost:5173 --out evaluation/stamp-trace.json

For each page, it counts the elements shown on screen (with a size, not hidden, leaving out scripts,
styles and the insides of SVG icons) and how many carry:

- data-lm-src: the exact source line with that tag, so a fix can go on that line;
- data-lm-use: only the line where a component was used, when the tag itself is inside a library.
"""

import argparse
import json
from datetime import date
from pathlib import Path

from playwright.sync_api import sync_playwright

# The 21 pages of shadcn-admin (MIT, github.com/satnaing/shadcn-admin), one per route file.
PAGES = ["/", "/apps", "/chats", "/help-center", "/settings", "/settings/account", "/settings/appearance",
         "/settings/display", "/settings/notifications", "/tasks", "/users", "/sign-in", "/sign-in-2", "/sign-up",
         "/forgot-password", "/otp", "/401", "/403", "/404", "/500", "/503"]

COUNT = """() => {
  const all = [...document.body.querySelectorAll('*')].filter(element =>
    !['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE'].includes(element.tagName) && !element.closest('svg *'))
    .filter(element => {
      const box = element.getBoundingClientRect();
      return box.width > 0 && box.height > 0 && getComputedStyle(element).visibility !== 'hidden';
    });
  return {
    elements: all.length,
    exactLine: all.filter(element => element.hasAttribute('data-lm-src')).length,
    anyLine: all.filter(element => element.hasAttribute('data-lm-src') || element.hasAttribute('data-lm-use')).length,
  };
}"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", required=True, help="where the stamped app is served")
    parser.add_argument("--out", type=Path, help="save the result as JSON")
    args = parser.parse_args(argv)
    pages = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        for route in PAGES:
            page.goto(args.base.rstrip("/") + route, wait_until="networkidle")
            page.wait_for_timeout(500)
            pages.append({"page": route, **page.evaluate(COUNT)})
        browser.close()
    total = {key: sum(entry[key] for entry in pages) for key in ("elements", "exactLine", "anyLine")}
    result = {"app": "shadcn-admin (MIT, github.com/satnaing/shadcn-admin)", "checkedOn": date.today().isoformat(),
              "how": "Each page loaded once in Chromium at 1280 by 900, from the production build with the stamp plugin. "
                     "Only elements shown on screen are counted. Nothing is clicked, so menus and dialogs that "
                     "open on a click are not counted.",
              "total": {**total, "exactLineShare": round(total["exactLine"] / total["elements"], 3),
                        "anyLineShare": round(total["anyLine"] / total["elements"], 3)},
              "pages": pages}
    print(json.dumps(result["total"], indent=1))
    if args.out:
        args.out.write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()
