"""Exercise the real browser workbench on a temporary local database."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def clean_server():
    with TemporaryDirectory() as directory:
        env = {**os.environ, "LANDMARK_DATA_DIR": directory}
        with subprocess.Popen([sys.executable, "-m", "landmark.server", "--port", "0"], cwd=ROOT, env=env,
                              stdout=subprocess.PIPE, text=True) as server:
            try:
                origin = server.stdout.readline().strip().split()[-1]
                if not origin.startswith("http://127.0.0.1:"):
                    raise RuntimeError("Local server failed to start.")
                yield origin
            finally:
                server.terminate()


def check(axe_path, site=None, run_benchmark=False):
    findings = {}
    failures = []
    measurements = {}
    with clean_server() as origin, sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 960}, accept_downloads=True)
        page = context.new_page()
        page.on("pageerror", lambda error: failures.append(str(error)))

        def audit(label):
            # Measure settled text, not a fade or reveal that is still running.
            page.evaluate("""() => Promise.all(document.getAnimations()
                .filter((animation) => animation.effect?.getTiming().iterations !== Infinity)
                .map((animation) => animation.finished.catch(() => null)))""")
            if axe_path:
                page.evaluate(axe_path.read_text())
                result = page.evaluate("""async () => (await axe.run(document, {runOnly: {
                    type:'tag', values:['wcag2a','wcag2aa','wcag21a','wcag21aa']
                }})).violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)}))""")
                findings[label] = result

        def fits(label):
            for width in (320, 390, 768, 1280):
                page.set_viewport_size({"width": width, "height": 844})
                sizes = page.evaluate("({page:document.documentElement.scrollWidth,viewport:innerWidth})")
                if sizes["page"] > width:
                    wide = page.evaluate("""() => Array.from(document.querySelectorAll('body *'))
                        .filter((node) => node.getBoundingClientRect().right > innerWidth + 1 && !node.closest('pre, .pitch-tabs, .table-scroll'))
                        .slice(0, 6).map((node) => `${node.tagName}.${node.className} in .${node.parentElement.className}`)""")
                    raise AssertionError((label, width, sizes, wide))
                measurements.setdefault(label, {})[str(width)] = sizes

        page.goto(origin)
        expect(page.locator("#problem-title")).to_be_visible()
        audit("pitch problem")
        page.get_by_role("button", name="Heard").click()
        expect(page.locator("#problem-transcript")).to_be_visible()
        audit("pitch problem heard")
        page.get_by_role("button", name="Seen").click()
        page.locator("#problem-title").focus()
        for tab in ("how", "demo", "metrics", "proof", "impact"):
            page.locator("body").press("ArrowRight")
            expect(page.locator(f'.tab-panel[data-tab="{tab}"] h1')).to_be_visible()
            if tab == "metrics":
                expect(page.locator(".metric-grid")).to_be_visible()
            if tab != "demo":
                audit(f"pitch {tab}")
            if tab == "how":
                page.get_by_role("button", name="Stop 2: Reproduce").click()
                page.locator("#stop-panel .term").first.click()
                expect(page.locator("#stop-panel .term-note")).to_be_visible()
                audit("pitch how stop and term")
                page.locator("#route [aria-current=step]").press("End")
                expect(page.locator("#stop-panel .match")).to_be_visible()
                audit("pitch how last stop")
                page.locator("#how-title").focus()
        page.locator("body").press("ArrowLeft")
        expect(page.locator("#proof-title")).to_be_visible()
        page.get_by_role("link", name="Try it live").click()
        expect(page.locator("#analyze-case")).to_be_visible()
        page.reload()
        expect(page.locator("#analyze-case")).to_be_visible()
        page.keyboard.press("Tab")
        expect(page.get_by_text("Skip to content")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("main#main")).to_be_focused()
        audit("desktop initial")
        page.locator("#analyze-case").focus()
        page.keyboard.press("Enter")
        expect(page.locator("#approve-run")).to_be_enabled(timeout=30000)
        audit("awaiting approval")
        page.locator("#approve-run").focus()
        page.keyboard.press("Enter")
        expect(page.locator(".result-badge")).to_have_text("Verified", timeout=30000)
        with page.expect_download() as downloaded:
            page.locator(".tech-details > summary").first.click()
            page.get_by_role("link", name="Download the evidence (.json)").click()
        receipt = json.loads(Path(downloaded.value.path()).read_text())
        assert receipt["status"] == "verified" and all(check["passed"] for check in receipt["after"])
        with page.expect_download() as download_source:
            page.locator('a[href$="/source"]').click()
        assert '<h1 class="h2">Checkout form</h1>' in Path(download_source.value.path()).read_text()
        audit("verified repair")
        page.get_by_role("button", name="History", exact=False).first.click()
        expect(page.locator(".history-item").first).to_be_visible()
        page.locator(".history-item").first.click()
        expect(page.locator(".result-badge")).to_have_text("Verified")
        page.locator('[data-case-index="3"]').click()
        page.locator("#analyze-case").click()
        expect(page.locator(".result-badge")).to_contain_text("Abstained", timeout=30000)
        assert page.locator("#approve-run").count() == 0
        audit("abstention")
        page.reload()
        expect(page.locator("#case-title")).to_contain_text("Unnamed")
        fits("case")
        page.set_viewport_size({"width":390,"height":844})
        audit("mobile review")
        page.set_viewport_size({"width": 1280, "height": 900})
        page.locator("[data-check-page]").click()
        expect(page.locator("#check-title")).to_be_visible()
        page.locator("#load-sample").click()
        expect(page.locator("#check-html")).not_to_have_value("")
        audit("page check form")
        page.locator("#check-page").click()
        expect(page.locator("#approve-run")).to_be_enabled(timeout=30000)
        expect(page.locator(".finding")).to_have_count(9)  # ten problems, two of them grouped
        audit("page check findings")
        page.locator("#approve-run").click()
        expect(page.locator(".result-badge")).to_have_text("Verified", timeout=30000)
        with page.expect_download() as fixed_page:
            page.locator('a[href$="/source"]').click()
        fixed = Path(fixed_page.value.path()).read_text()
        assert '<label for="full-name">Full name</label>' in fixed and '<h1 class="h2">' in fixed
        audit("page check verified")

        # The same page again, this time accepting Landmark's suggestions before approving.
        page.locator("[data-check-page]").click()
        page.locator("#load-sample").click()
        expect(page.locator("#check-html")).not_to_have_value("")
        page.locator("#check-page").click()
        expect(page.locator("#apply-suggestions")).to_be_disabled(timeout=30000)
        page.get_by_role("button", name="Choose every ready suggestion").click()
        expect(page.locator("#apply-suggestions")).to_be_enabled()
        audit("suggestions chosen")
        page.locator("#apply-suggestions").click()
        expect(page.locator(".finding-accepted").first).to_be_visible(timeout=60000)
        audit("suggestions added to the change")
        page.locator("#approve-run").click()
        expect(page.locator(".result-badge")).to_have_text("Verified", timeout=60000)
        audit("suggestions verified")

        page.locator("[data-check-page]").click()
        page.locator("#site-url").fill("localhost")
        page.locator("#check-site").click()
        expect(page.locator("#site-error")).to_contain_text("public website")
        audit("website refused")
        if site:
            page.locator("#site-url").fill(site)
            page.locator("#check-site").click()
            expect(page.locator(".result-badge")).to_have_text("Report ready", timeout=90000)
            assert page.locator("#approve-run").count() == 0
            audit("website report")
            fits("website report")
        page.goto(f"{origin}/#metrics")
        expect(page.locator(".metric-grid")).to_be_visible()
        fits("metrics")
        if run_benchmark:
            page.locator("#run-benchmark").click()
            expect(page.locator(".metric-stage")).to_be_visible()
            audit("benchmark running")
            expect(page.locator(".metric-when")).to_contain_text("Run just now", timeout=240000)
            audit("benchmark finished")
        browser.close()
    return {"browser": "Chromium via Playwright", "flow":"pitch tabs, Seen/Heard toggle, route explorer and term notes, keyboard analysis and approval, JSON/HTML download, history, abstention, reload, whole-page check of the sample page with approval and verification, accepted suggestions, refused website address, saved metrics"
            + (", live website report" if site else "") + (", live benchmark run" if run_benchmark else ""),
            "widths": measurements, "axeVersion":"4.10.3" if axe_path else None, "axeViolations": findings,
            "pageErrors":failures}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--axe", type=Path, default=ROOT / "landmark/vendor/axe.min.js", help="Path to axe.min.js (the bundled axe-core 4.10.3 by default)")
    parser.add_argument("--site", help="Also check this public website, which needs the internet")
    parser.add_argument("--benchmark", action="store_true", help="Also run the benchmark from the Metrics tab")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = check(args.axe, args.site, args.benchmark)
    content = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(content)
    print(content)
    if report["pageErrors"] or any(report["axeViolations"].values()):
        raise SystemExit(1)
