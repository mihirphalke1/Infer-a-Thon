"""Exercise the real browser workbench on a temporary local database."""

import argparse
from contextlib import contextmanager
import json
import re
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


def check(axe_path, scheme="light"):
    findings = {}
    failures = []
    measurements = {}
    with clean_server() as origin, sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 960}, accept_downloads=True, color_scheme=scheme)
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
                findings[label if scheme == "light" else f"{label} ({scheme})"] = result

        def fits(label):
            for width in (320, 390, 768, 1280):
                page.set_viewport_size({"width": width, "height": 844})
                sizes = page.evaluate("({page:document.documentElement.scrollWidth,viewport:innerWidth})")
                if sizes["page"] > width:
                    wide = page.evaluate("""() => Array.from(document.querySelectorAll('body *'))
                        .filter((node) => node.getBoundingClientRect().right > innerWidth + 1 && !node.closest('pre, .pitch-tabs, .table-scroll'))
                        .slice(0, 6).map((node) => `${node.tagName}.${node.className} in .${node.parentElement.className}`)""")
                    raise AssertionError((label, width, sizes, wide))
                measurements.setdefault(label if scheme == "light" else f"{label} ({scheme})", {})[str(width)] = sizes

        page.goto(origin)
        expect(page.locator("#problem-title")).to_be_visible()
        audit("pitch problem")
        page.get_by_role("button", name="Heard").click()
        expect(page.locator("#problem-transcript")).to_be_visible()
        audit("pitch problem heard")
        page.get_by_role("button", name="Seen").click()
        page.locator("#problem-title").focus()
        for tab in ("how", "demo", "proof", "impact"):
            page.locator("body").press("ArrowRight")
            expect(page.locator(f'.tab-panel[data-tab="{tab}"] h1')).to_be_visible()
            if tab == "proof":
                expect(page.locator(".score-terms").first).to_be_visible()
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
        expect(page.locator("#way-website")).to_be_visible()
        page.reload()
        expect(page.locator("#way-website")).to_be_visible()
        page.keyboard.press("Tab")
        expect(page.get_by_text("Skip to content")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator("main#main")).to_be_focused()
        audit("three ways")
        fits("three ways")

        # A website: only the extension, with its steps. There is no address box.
        page.locator("#way-website").click()
        expect(page.locator("#way-title")).to_be_focused()
        expect(page.locator(".way-steps li")).to_have_count(6)
        expect(page.locator(".way-steps a.command-link").first).to_have_attribute("href", re.compile(r"archive/refs/heads/mentoring-demo\.zip$"))
        expect(page.locator(".way-steps a.command-link").nth(1)).to_have_attribute("href", re.compile(r"github\.com/mihirphalke1/Infer-a-Thon/tree/mentoring-demo"))
        expect(page.locator(".way-steps .command-text")).to_have_count(1)
        expect(page.locator(".way-steps .command-text")).to_have_text("make setup PYTHON=python3.12 && make dev")
        expect(page.locator(".way-website .extension-note")).to_contain_text("Chrome Web Store")
        assert page.locator("#site-url").count() == 0
        audit("website way")
        fits("website way")
        page.locator(".back-action").click()

        # Terminal, CI or agent: the Claude Code command first, then the repository for the terminal and CI.
        page.locator("#way-terminal").click()
        expect(page.locator(".command-text")).to_have_count(4)  # 3 for the agent, then the workflow
        expect(page.locator(".command-text").nth(0)).to_contain_text("landmark-mcp --setup")
        expect(page.locator(".command-text").nth(1)).to_contain_text("claude mcp add landmark")
        expect(page.locator(".command-text").nth(1)).to_contain_text("@mentoring-demo")
        expect(page.locator(".command-prompts")).to_have_count(0)
        expect(page.locator(".agent-choice button[aria-pressed=true]")).to_have_text("Claude Code")
        page.locator(".agent-choice button", has_text="Codex").click()  # the same steps for Codex
        expect(page.locator(".command-text").nth(1)).to_contain_text("codex mcp add landmark")
        expect(page.locator(".command-text").nth(2)).to_have_text("codex mcp list")
        audit("terminal way, Codex")
        page.locator(".agent-choice button", has_text="Claude Code").click()
        expect(page.locator(".command-yaml")).to_contain_text("runs-on: ubuntu-24.04")
        expect(page.locator(".command-yaml")).to_contain_text("paths: .")
        expect(page.locator(".command-hint")).to_have_count(1)
        expect(page.locator(".command-link").nth(1)).to_have_attribute("href", re.compile(r"#quick-start$"))
        with page.expect_download() as download:
            page.locator("#download-workflow").click()
        assert download.value.suggested_filename == "landmark.yml"
        expect(page.locator(".command-link").first).to_have_attribute("href", re.compile(r"archive/refs/heads/mentoring-demo\.zip$"))
        expect(page.locator(".command-link").nth(1)).to_have_attribute("href", re.compile(r"github\.com/mihirphalke1/Infer-a-Thon"))
        audit("terminal way")
        fits("terminal way")
        page.locator(".back-action").click()

        # An HTML file: check a sample, approve the fix, and see it proved.
        page.locator("#way-file").click()
        page.locator("#check-file").set_input_files(str(Path(__file__).resolve().parents[1] / "web" / "samples" / "newsletter.html"))
        expect(page.locator(".file-status")).to_contain_text("newsletter.html")
        audit("page check form")
        page.locator("#check-page").focus()
        page.keyboard.press("Enter")
        expect(page.locator("#approve-run")).to_be_enabled(timeout=30000)
        expect(page.locator(".finding")).to_have_count(9)  # ten problems, two of them grouped
        audit("page check findings")
        page.locator("#approve-run").focus()
        page.keyboard.press("Enter")
        expect(page.locator(".result-badge")).to_have_text("Verified", timeout=30000)
        with page.expect_download() as downloaded:
            page.locator(".tech-details > summary").first.click()
            page.get_by_role("link", name="Download the evidence (.json)").click()
        receipt = json.loads(Path(downloaded.value.path()).read_text())
        assert receipt["status"] == "verified" and all(check["passed"] for check in receipt["after"])
        with page.expect_download() as fixed_page:
            page.locator('a[href$="/source"]').click()
        fixed = Path(fixed_page.value.path()).read_text()
        assert '<label for="full-name">Full name</label>' in fixed and '<h1 class="h2">' in fixed
        audit("page check verified")
        page.locator('[data-view="seeit"]').click()
        expect(page.locator(".see-frame")).to_have_attribute("src", re.compile(r"/view\?see=designed$"))
        page.get_by_role("radio", name="Red-green colour blind").check()
        expect(page.locator(".see-frame")).to_have_attribute("src", re.compile(r"/view\?see=deuteranopia$"))
        expect(page.frame_locator(".see-frame").locator("#landmark-see-filter")).to_have_count(1)
        page.get_by_role("radio", name="After the fix").check()
        expect(page.locator(".see-frame")).to_have_attribute("src", re.compile(r"/view-after\?see=deuteranopia$"))
        assert "<h1" in page.frame_locator(".see-frame").locator("body").inner_html()
        audit("see it")
        page.get_by_role("radio", name="Screen reader only").check()
        expect(page.locator(".see-reader-list")).to_contain_text("heading level 1, Join the library newsletter")
        audit("see it screen reader")
        page.get_by_role("radio", name="As designed").check()
        page.locator('[data-view="review"]').click()
        page.reload()
        expect(page.locator("#case-title")).to_be_visible()
        fits("case")
        page.set_viewport_size({"width": 390, "height": 844})
        audit("mobile review")
        page.set_viewport_size({"width": 1280, "height": 900})

        # Past checks: closed until asked for, then each one opens again.
        page.locator(".back-action").click()
        page.locator(".past-checks > summary").click()
        page.locator(".history-item").first.click()
        expect(page.locator(".result-badge")).to_have_text("Verified")

        # The same page again, this time accepting Landmark's suggestions before approving.
        page.locator(".back-action").click()
        page.locator("#way-file").click()
        page.locator("#check-file").set_input_files(str(Path(__file__).resolve().parents[1] / "web" / "samples" / "newsletter.html"))
        expect(page.locator("#check-html")).not_to_have_value("")
        page.locator("#check-page").click()
        expect(page.locator("#apply-suggestions")).to_be_disabled(timeout=30000)
        page.get_by_role("button", name="Choose every ready suggestion").click()
        expect(page.locator("#apply-suggestions")).to_be_enabled()
        expect(page.locator("#approve-run")).to_be_disabled()  # unsent choices pause approval
        page.locator(".fix-choice input").first.uncheck()  # leave one certain fix out
        audit("suggestions chosen")
        page.locator("#apply-suggestions").click()
        expect(page.locator(".finding-accepted").first).to_be_visible(timeout=60000)
        expect(page.locator(".finding.is-left-out")).to_have_count(1)
        expect(page.locator(".finding.is-left-out .finding-note")).to_contain_text("You left this fix out")
        expect(page.locator("#approve-run")).to_be_enabled()
        audit("suggestions added to the change")
        page.locator("#approve-run").click()
        expect(page.locator(".result-badge")).to_have_text("Verified", timeout=60000)
        audit("suggestions verified")
        page.goto(f"{origin}/#metrics")  # the old address still opens Evaluation
        expect(page.locator(".score-terms").first).to_be_visible()
        fits("metrics")
        browser.close()
    return {"browser": "Chromium via Playwright", "flow":"pitch tabs, Seen/Heard toggle, route explorer and term notes, the three ways in, the extension steps, the Claude Code command and repository link, whole-page check of the sample page with keyboard approval and verification, JSON/HTML download, See it, reload, past checks, accepted suggestions with one certain fix left out, saved metrics",
            "widths": measurements, "axeVersion":"4.10.3" if axe_path else None, "axeViolations": findings,
            "pageErrors":failures}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--axe", type=Path, default=ROOT / "landmark/vendor/axe.min.js", help="Path to axe.min.js (the bundled axe-core 4.10.3 by default)")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = check(args.axe)
    # The whole flow again in the dark theme, which the page picks from the system setting.
    dark = check(args.axe, scheme="dark")
    report["axeViolations"].update(dark["axeViolations"])
    report["widths"].update(dark["widths"])
    report["pageErrors"] += dark["pageErrors"]
    report["themes"] = ["light", "dark"]
    content = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(content)
    print(content)
    if report["pageErrors"] or any(report["axeViolations"].values()):
        raise SystemExit(1)
