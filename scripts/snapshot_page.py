"""Save a static copy of a public web page that Landmark can check.

The page is opened in the same sandbox as "Check a website" (landmark/sandbox.py). The copy has no
scripts, frames or event handlers, and its stylesheets are copied in so colors match the real site.

    python -m scripts.snapshot_page out.html --url URL --license "CC BY-SA 4.0"
"""

import argparse
from pathlib import Path

from landmark.sandbox import FetchError, fetch


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target", type=Path)
    parser.add_argument("--url", required=True)
    parser.add_argument("--license", required=True, help="the licence that lets you keep a copy of this page")
    args = parser.parse_args()
    try:
        page = fetch(args.url)
    except FetchError as exc:
        parser.exit(1, f"{exc}\n")
    html = page["html"].replace("Scripts, frames", f"Content license: {args.license}. Scripts, frames", 1)
    args.target.write_text(html, encoding="utf-8")
    print(f"{args.target}: {args.target.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
