"""Download the W3C ACT Rules test cases and the Bootstrap pages that the benchmark uses.

    python -m scripts.fetch_benchmark

The benchmark itself (python -m landmark.benchmark) runs offline on the saved copies.
"""

import json
from pathlib import Path
from urllib.request import Request, urlopen

from landmark.benchmark import ACT_RULES, DATA
from landmark.sandbox import fetch

SOURCE = "https://act-rules.github.io/testcases.json"
BOOTSTRAP = {
    "checks-radios": "https://getbootstrap.com/docs/5.3/forms/checks-radios/",
    "form-layout": "https://getbootstrap.com/docs/5.3/forms/layout/",
    "input-group": "https://getbootstrap.com/docs/5.3/forms/input-group/",
    "floating-labels": "https://getbootstrap.com/docs/5.3/forms/floating-labels/",
    "validation": "https://getbootstrap.com/docs/5.3/forms/validation/",
    "checkout": "https://getbootstrap.com/docs/5.3/examples/checkout/",
}


def _read(url):
    with urlopen(Request(url, headers={"User-Agent": "landmark-benchmark/1.0"}), timeout=30) as response:
        return response.read().decode("utf-8")


def main():
    cases = []
    for case in json.loads(_read(SOURCE))["testcases"]:
        if case["ruleId"] in ACT_RULES and case["url"].endswith(".html"):
            cases.append({"id": case["testcaseId"][:12], "rule": case["ruleId"], "ruleName": case["ruleName"],
                          "title": case["testcaseTitle"], "expected": case["expected"], "url": case["url"],
                          "html": _read(case["url"])})
    (DATA / "act-cases.json").write_text(json.dumps(
        {"source": SOURCE, "cases": cases}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(cases)} W3C test cases")
    for name, url in BOOTSTRAP.items():
        page = fetch(url)["html"].replace("Scripts, frames", "Content license: MIT. Scripts, frames", 1)
        (DATA / "pages" / f"{name}.html").write_text(page, encoding="utf-8")
        print(f"{name}: {len(page):,} characters")


if __name__ == "__main__":
    main()
