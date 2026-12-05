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


def check(axe_path):
    findings = {}
    failures = []
    measurements = {}
    with clean_server() as origin, sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 960}, accept_downloads=True)
        page = context.new_page()
        page.on("pageerror", lambda error: failures.append(str(error)))

        def audit(label):
            if axe_path:
                page.evaluate(axe_path.read_text())
                result = page.evaluate("""async () => (await axe.run(document, {runOnly: {
                    type:'tag', values:['wcag2a','wcag2aa','wcag21a','wcag21aa']
                }})).violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)}))""")
                findings[label] = result

        page.goto(origin)
        expect(page.locator("#analyze-case")).to_be_visible()
        page.keyboard.press("Tab")
        expect(page.get_by_text("Skip to workbench")).to_be_focused()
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
            page.get_by_role("link", name="Export JSON").click()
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
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({"width": width, "height": 844})
            sizes = page.evaluate("({page:document.documentElement.scrollWidth,viewport:innerWidth})")
            assert sizes["page"] <= width, (width, sizes)
            measurements[str(width)] = sizes
        page.set_viewport_size({"width":390,"height":844})
        audit("mobile review")
        add = page.get_by_role("button", name="Add case", exact=False).first
        add.click()
        audit("mobile import")
        page.keyboard.press("Escape")
        expect(add).to_be_focused()
        add.click()
        page.get_by_label("Title", exact=True).fill("Imported checkout")
        original = json.loads((ROOT / "cases/catalog.json").read_text())[0]
        page.get_by_label("Issue report").fill(original["report"])
        page.locator('input[type="file"]').set_input_files(ROOT / "cases/checkout.html")
        page.locator('#intake-form button[type="submit"]').click()
        expect(page.locator("#case-title")).to_have_text("Imported checkout")
        page.locator("#analyze-case").click()
        expect(page.locator("#approve-run")).to_be_enabled(timeout=30000)
        page.locator("#approve-run").click()
        expect(page.locator(".result-badge")).to_have_text("Verified", timeout=30000)
        browser.close()
    return {"browser": "Chromium via Playwright", "flow":"keyboard analysis and approval, JSON/HTML download, history, abstention, reload, local file intake and verification",
            "widths": measurements, "axeVersion":"4.10.3" if axe_path else None, "axeViolations": findings,
            "pageErrors":failures}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--axe", type=Path, help="Path to axe-core 4.10.3 axe.min.js for optional WCAG A/AA checks")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = check(args.axe)
    content = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(content)
    print(content)
    if report["pageErrors"] or any(report["axeViolations"].values()):
        raise SystemExit(1)
