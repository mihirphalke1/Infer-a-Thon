"""Measure Landmark against answers it did not write.

Four measurements, each reproducible offline with ``python -m landmark.benchmark``:

1. Finding: W3C's own ACT Rules test cases say which examples break a rule and which don't. Landmark
   and axe-core are scored on exactly the same files.
2. Fixing: real Bootstrap pages with correct labels have every label disconnected. The page's original
   code is the answer key, so a field given another field's name counts as a wrong fix.
3. Holding back: small forms where the right label can't be known. Any automatic fix is a wrong fix.
4. Suggesting colors: each suggested color is put into the page and measured again by axe.
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from threading import Lock, Thread
from time import monotonic

from . import axe, browser, scan
from .paths import ROOT
from .repairs import Markup, _apply, _set_attribute
from .workflow import _reproduced_defects, _verify_playbook

DATA = ROOT / "benchmark"
RECORDED = ROOT / "evaluation" / "benchmark.json"

# ACT rule -> Landmark's kind of finding, and the axe rules that cover the same requirement.
ACT_RULES = {
    "e086e5": ("label", {"label", "select-name", "aria-input-field-name", "aria-toggle-field-name"}),
    "23a2a8": ("image", {"image-alt", "role-img-alt", "svg-img-alt"}),
    "c487ae": ("link", {"link-name", "area-alt", "aria-command-name"}),
    "97a4e1": ("button", {"button-name", "input-button-name", "aria-command-name"}),
    "b5c3f8": ("lang", {"html-has-lang"}),
    "afw4f7": ("contrast", {"color-contrast"}),
    "2779a5": ("title", {"document-title"}),
}


def _score(rows, checker):
    broken = [row for row in rows if row["expected"] == "failed"]
    fine = [row for row in rows if row["expected"] != "failed"]
    return {"found": sum(row[checker] for row in broken), "broken": len(broken),
            "falseAlarms": sum(row[checker] for row in fine), "fine": len(fine)}


def _scan(chromium, html):
    state = browser.inspect_in(chromium, html)
    findings, patched, details = scan.plan(html, state, _reproduced_defects(state))
    return state, findings, patched, details


def _finding(chromium, cases, step):
    rows, skipped = [], 0
    for case in cases:
        if "<script" in case["html"].lower():
            skipped += 1  # Landmark never runs a page's code, so these can't be judged.
            step()
            continue
        kind, axe_rules = ACT_RULES[case["rule"]]
        _, findings, _, _ = _scan(chromium, case["html"])
        second = axe.check_in(chromium, case["html"])
        rows.append({"id": case["id"], "rule": case["rule"], "ruleName": case["ruleName"], "kind": kind,
                     "title": case["title"], "expected": case["expected"], "url": case["url"],
                     "landmark": any(finding["kind"] == kind for finding in findings),
                     "axe": any(item["id"] in axe_rules for item in second["violations"])})
        step()
    rules = []
    for rule, (kind, _) in ACT_RULES.items():
        mine = [row for row in rows if row["rule"] == rule]
        rules.append({"rule": rule, "name": mine[0]["ruleName"], "kind": kind,
                      "landmark": _score(mine, "landmark"), "axe": _score(mine, "axe")})
    return {"cases": len(rows), "skippedScripts": skipped, "landmark": _score(rows, "landmark"),
            "axe": _score(rows, "axe"), "rules": rules,
            "misses": [{key: row[key] for key in ("ruleName", "title", "expected", "landmark", "axe", "url")} for row in rows
                       if row["landmark"] != (row["expected"] == "failed") or row["axe"] != (row["expected"] == "failed")]}


def disconnect_labels(html):
    """Remove every label's ``for``, and return the broken page with the original names as the answer key."""
    elements = Markup(html, lenient=True).elements
    fields = [element for element in elements if element.tag in scan._FIELDS]
    by_id = {element.attrs["id"]: index for index, element in enumerate(fields) if element.attrs.get("id")}
    edits, answers = [], {}
    for label in elements:
        if label.tag != "label" or label.attrs.get("for") not in by_id:
            continue
        if any(node.tag in scan._FIELDS for node in scan._descendants(label)):
            continue
        answers.setdefault(by_id[label.attrs["for"]], []).append(scan._label_text(html, label))
        edits.append(_set_attribute(label, "for", None))
    return _apply(html, *edits), answers


def _fixing(chromium, pages, step):
    results = []
    for path in pages:
        started = monotonic()
        broken, answers = disconnect_labels(path.read_text(encoding="utf-8"))
        state, findings, patched, details = _scan(chromium, broken)
        seconds = monotonic() - started
        unnamed = {field["index"] for field in state["audit"]["fields"] if not field["label"] and not field["named"]}
        key = {index: names for index, names in answers.items() if index in unnamed}
        given = {int(index): name for index, name in (details or {}).get("labels", {}).items()}
        right = sum(given.get(index) in names for index, names in key.items())
        wrong = sum(name not in answers.get(index, []) for index, name in given.items())
        passed, axe_before, axe_after = None, None, None
        if patched:
            after, remaining, _, _ = _scan(chromium, patched)
            checks = scan.verify({"scan": details}, state, after, remaining, _verify_playbook)
            before_axe, after_axe = axe.check_in(chromium, broken), axe.check_in(chromium, patched)
            checks.append(axe.compare(before_axe, after_axe))
            passed = all(check["passed"] for check in checks)
            axe_before, axe_after = (sum(item["count"] for item in result["violations"]) for result in (before_axe, after_axe))
        results.append({"page": path.stem, "broken": len(key), "right": right, "wrong": wrong,
                        "leftToPerson": len(key) - sum(index in given for index in key),
                        "nothingElseBroke": passed, "axeBefore": axe_before, "axeAfter": axe_after,
                        "seconds": round(seconds, 2)})
        step()
    total = lambda name: sum(result[name] for result in results)
    return {"pages": results, "broken": total("broken"), "right": total("right"), "wrong": total("wrong"),
            "leftToPerson": total("leftToPerson"), "nothingElseBroke": sum(bool(result["nothingElseBroke"]) for result in results),
            "medianSeconds": sorted(result["seconds"] for result in results)[len(results) // 2]}


def _holding(chromium, traps, step):
    rows = []
    for trap in traps:
        _, _, _, details = _scan(chromium, f'<!doctype html><html lang="en"><head><title>Form</title></head>'
                                           f'<body><h1>Form</h1>{trap["html"]}</body></html>')
        rows.append({"name": trap["name"], "heldBack": not (details or {}).get("labels")})
        step()
    return {"traps": rows, "heldBack": sum(row["heldBack"] for row in rows), "total": len(rows)}


def _colors(chromium, pages, step):
    tried, passed, before, after = 0, 0, 0, 0

    def low_contrast(page):
        return sum(item["count"] for item in axe.check_in(chromium, page)["violations"] if item["id"] == "color-contrast")

    for html in pages:
        state, findings, _, _ = _scan(chromium, html)
        choices = {finding["key"]: finding["suggestion"]["value"] for finding in findings
                   if finding["kind"] == "contrast" and (finding.get("suggestion") or {}).get("canApply")}
        if choices:
            _, patched, details = scan.plan(html, state, _reproduced_defects(state), choices, set(choices))
            _, left, _, _ = _scan(chromium, patched)
            still = {finding["key"] for finding in left}
            tried += len(details["applied"])
            passed += sum(key not in still for key in details["applied"])
            before, after = before + low_contrast(html), after + low_contrast(patched)
        step()
    return {"tried": tried, "passed": passed, "axeBefore": before, "axeAfter": after}


def run(progress=lambda done, total, stage: None):
    """Run everything in one browser and return the results."""
    from playwright.sync_api import sync_playwright
    cases = json.loads((DATA / "act-cases.json").read_text(encoding="utf-8"))["cases"]
    traps = json.loads((DATA / "traps.json").read_text(encoding="utf-8"))
    pages = sorted((DATA / "pages").glob("*.html"))
    contrast = [case["html"] for case in cases if case["rule"] == "afw4f7" and case["expected"] == "failed"
                and "<script" not in case["html"]] + [path.read_text(encoding="utf-8") for path in pages]
    total, done, stage = len(cases) + len(pages) + len(traps) + len(contrast), 0, ""

    def step():
        nonlocal done
        done += 1
        progress(done, total, stage)

    started = monotonic()
    with sync_playwright() as playwright:
        chromium = browser.launch(playwright)
        try:
            stage = "Finding problems in W3C’s test pages"
            progress(0, total, stage)
            finding = _finding(chromium, cases, step)
            stage = "Fixing real forms with their labels disconnected"
            fixing = _fixing(chromium, pages, step)
            stage = "Trying forms that should be left alone"
            holding = _holding(chromium, traps, step)
            stage = "Testing the suggested colors"
            colors = _colors(chromium, contrast, step)
            version = chromium.version
        finally:
            chromium.close()
    return {"ranAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "seconds": round(monotonic() - started, 1), "chromium": version, "axe": axe.VERSION,
            "finding": finding, "fixing": fixing, "holding": holding, "colors": colors}


class Live:
    """One benchmark run at a time, in the background, with progress the Metrics page can show."""

    def __init__(self, runner=run):
        self._runner, self._lock = runner, Lock()
        self._state = {"state": "idle", "done": 0, "total": 0, "stage": "", "error": None, "live": None}

    def status(self):
        with self._lock:
            recorded = json.loads(RECORDED.read_text(encoding="utf-8")) if RECORDED.is_file() else None
            return {**self._state, "recorded": recorded}

    def start(self):
        with self._lock:
            if self._state["state"] != "running":
                self._state.update(state="running", done=0, total=0, stage="Starting the browser", error=None)
                Thread(target=self._work, daemon=True).start()
        return self.status()

    def _work(self):
        def progress(done, total, stage):
            with self._lock:
                self._state.update(done=done, total=total, stage=stage)
        try:
            result = self._runner(progress)
        except Exception:
            import logging
            logging.exception("Benchmark failed")
            with self._lock:
                self._state.update(state="failed", error="The benchmark could not finish. Check that Chromium is installed.")
        else:
            with self._lock:
                self._state.update(state="finished", live=result)


def regressions(result, recorded):
    """What got worse than the saved results, in plain words."""
    worse = []
    now, then = result["finding"]["landmark"], recorded["finding"]["landmark"]
    if now["found"] < then["found"]:
        worse.append(f"found {now['found']} problems, down from {then['found']}")
    if now["falseAlarms"] > then["falseAlarms"]:
        worse.append(f"{now['falseAlarms']} false alarms, up from {then['falseAlarms']}")
    now, then = result["fixing"], recorded["fixing"]
    if now["right"] < then["right"]:
        worse.append(f"{now['right']} labels right, down from {then['right']}")
    if now["wrong"] > then["wrong"]:
        worse.append(f"{now['wrong']} wrong fixes, up from {then['wrong']}")
    if now["nothingElseBroke"] < len(now["pages"]):
        worse.append("a fix broke something else on a page")
    if result["holding"]["heldBack"] < result["holding"]["total"]:
        worse.append("an unclear form was edited")
    if result["colors"]["passed"] < result["colors"]["tried"]:
        worse.append("a suggested color did not pass")
    return worse


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, help=f"save the results, for example to {RECORDED.name}")
    parser.add_argument("--check", action="store_true", help="fail if any score is worse than the saved results")
    arguments = parser.parse_args()
    result = run(lambda done, total, stage: sys.stderr.isatty() and print(
        f"\r{done}/{total} {stage:<55}", end="", flush=True, file=sys.stderr))
    finding, fixing, holding, colors = (result[name] for name in ("finding", "fixing", "holding", "colors"))
    print(f"\n\nFinding ({finding['cases']} W3C test cases)")
    for name in ("landmark", "axe"):
        score = finding[name]
        print(f"  {name:<9} found {score['found']}/{score['broken']} problems, {score['falseAlarms']} false alarms in {score['fine']}")
    print(f"Fixing      {fixing['right']}/{fixing['broken']} labels right, {fixing['wrong']} wrong, {fixing['leftToPerson']} left to a person")
    print(f"Safety      {fixing['nothingElseBroke']}/{len(fixing['pages'])} pages with nothing else broken")
    print(f"Holding     {holding['heldBack']}/{holding['total']} unclear forms left alone")
    print(f"Colors      {colors['passed']}/{colors['tried']} suggested colors pass, and axe went from {colors['axeBefore']} low-contrast texts to {colors['axeAfter']}")
    print(f"Took {result['seconds']} s")
    if arguments.check:
        worse = regressions(result, json.loads(RECORDED.read_text(encoding="utf-8")))
        if worse:
            raise SystemExit("Worse than the saved results: " + "; ".join(worse))
        print("No score is worse than the saved results.")
    if arguments.output:
        arguments.output.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
