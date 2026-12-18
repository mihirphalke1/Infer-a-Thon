import http.client
import json
import threading
import unittest
from unittest.mock import Mock

from landmark.server import LocalServer


class OriginTests(unittest.TestCase):
    """Only the app itself may change things. Landmark Lens may hand over a page, and nothing else."""

    def setUp(self):
        workflow = Mock()
        workflow.check_capture.return_value = ({"id": "c", "title": "Shop", "kind": "site", "html": "<p>x</p>"}, {"id": "r" * 32})
        self.workflow = workflow
        self.server = LocalServer(0, workflow)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_address[1]

    def post(self, path, origin, site):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Content-Type": "application/json", "Origin": origin}
        if site:
            headers["Sec-Fetch-Site"] = site
        connection.request("POST", path, json.dumps({"url": "https://shop.example/", "html": "<p>x</p>"}), headers)
        status = connection.getresponse().status
        connection.close()
        return status

    def test_lens_can_send_a_page_but_web_pages_and_other_routes_are_refused(self):
        lens = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
        self.assertEqual(self.post("/api/captures", lens, "none"), 201)
        self.assertEqual(self.post("/api/captures", "moz-extension://1b2c3d4e-0000-4000-8000-000000000000", None), 201)
        self.assertEqual(self.post("/api/captures", "https://evil.example", "cross-site"), 403)
        self.assertEqual(self.post("/api/captures", "null", "cross-site"), 403)
        self.assertEqual(self.post("/api/pages", lens, "none"), 403)
        self.assertEqual(self.post("/api/sites", lens, "none"), 403)
        self.assertEqual(self.workflow.check_capture.call_count, 2)
        self.workflow.check_page.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class RealSitesTests(unittest.TestCase):
    def test_the_summary_counts_each_verdict_and_leaves_out_sites_not_checked(self):
        from landmark import realsites
        sites = [{"url": "a", "status": "reported", "flags": [{"verdict": "real"}, {"verdict": "false alarm"}]},
                 {"url": "b", "status": "reported", "flags": []},
                 {"url": "c", "status": "blocked", "flags": []},
                 {"url": "d", "status": "not checked", "flags": []}]
        self.assertEqual(realsites.summarize(sites), {"sites": 4, "checked": 2, "blocked": 1, "failed": 1, "clean": 1,
                                                      "flags": 2, "real": 1, "falseAlarms": 1, "unsure": 0})

    def test_the_saved_review_gives_every_flag_a_verdict(self):
        from landmark import realsites
        saved = realsites.load()
        self.assertIsNotNone(saved)
        for site in saved["sites"]:
            for flag in site["flags"]:
                self.assertIn(flag["verdict"], ("real", "false alarm", "unsure"))
                self.assertTrue(flag["why"])


class StandardScoresTests(unittest.TestCase):
    def test_the_scores_on_the_proof_page_match_the_saved_results(self):
        import json
        import re
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        page = (root / "web" / "index.html").read_text()
        section = page[page.index('id="scores-title"'):page.index('id="fixing-title"')]
        saved = lambda name: json.loads((root / "evaluation" / name).read_text())
        percent = lambda value: f"{round(value * 100)}%"

        def scores(hits, misses, false):
            precision, recall = hits / (hits + false), hits / (hits + misses)
            return ", ".join([percent(precision), percent(recall), percent(2 * precision * recall / (precision + recall))])

        def check(caption, row, hits, misses, false, rejected):
            # The four counts, in the order the box shows them, then the scores worked out from them.
            start = section.index(f"<caption>{caption}</caption>")
            box = section[start:section.index("</table>", start)]
            self.assertEqual([int(value) for value in re.findall(r'<td class="\w+">(\d+)<span>', box)],
                             [hits, misses, false, rejected], caption)
            start = section.index(f'<th scope="row">{row}</th>')
            line = section[start:section.index("</tr>", start)]
            self.assertEqual("".join(f"<td>{value}</td>" for value in scores(hits, misses, false).split(", ")),
                             "".join(re.findall(r"<td>[^<]+</td>", line)), row)

        bench = saved("benchmark.json")
        landmark = bench["finding"]["landmark"]
        check("1. Finding problems", "1. Finding problems",
              landmark["found"], landmark["broken"] - landmark["found"], landmark["falseAlarms"], landmark["fine"] - landmark["falseAlarms"])
        fixing, holding = bench["fixing"], bench["holding"]
        self.assertEqual(fixing["wrong"], 0)
        check("2. Fixing labels", "2. Fixing labels", fixing["right"], fixing["leftToPerson"],
              holding["total"] - holding["heldBack"], holding["heldBack"])
        # Test 3: flags on held-out real websites. No answer key, so precision only.
        sites = saved("real-sites.json")["sites"]
        reported = [site for site in sites if site["status"] == "reported"]
        verdicts = [flag["verdict"] for site in reported for flag in site["flags"]]
        real, false, unsure = (verdicts.count(name) for name in ("real", "false alarm", "unsure"))
        start = section.index("<caption>3. Flags on real websites</caption>")
        box = section[start:section.index("</table>", start)]
        self.assertEqual([int(value) for value in re.findall(r'<td class="\w+">(\d+)<span>', box)], [real, false, unsure])
        start = section.index('<th scope="row">3. Flags on real websites</th>')
        line = section[start:section.index("</tr>", start)]
        self.assertIn(f"<td>{percent(real / (real + false + unsure))}</td>", line)
        self.assertIn(f"The {len(reported)} websites", section)
        self.assertIn(f"{sum(site['status'] == 'blocked' for site in sites)} more sites refused automated browsers", section)
        for site in reported:
            self.assertIn(f'href="{site["url"]}"', section)
        # The picture check, now shown with what SIE adds.
        pictures = saved("swap.json")["pictures"]
        caught, swapped = pictures["caught"] + pictures["foreignCaught"], pictures["swapped"] + pictures["foreign"]
        sie = page[page.index('id="sie-proof-title"'):]
        self.assertIn(f"We moved {swapped} real descriptions onto the wrong picture. SIE caught {caught}.", sie)
        self.assertIn(f"It also flagged {pictures['original']} pictures", sie)
        different = page[page.index('id="different-title"'):page.index('id="sie-proof-title"')]
        self.assertIn(f"{fixing['right']} labels fixed and {fixing['wrong']} wrong", different)
        self.assertIn(f"caught {caught} of {swapped} descriptions", different)
        self.assertIn(f"{holding['heldBack']} of {holding['total']} such forms", different)
        self.assertNotIn("axe", page[page.index('id="proof-title"'):page.index('data-tab="impact"')])
        for url in saved("swap.json")["pages"]["first"] + saved("swap.json")["pages"]["second"]:
            self.assertIn(f'href="{url}"', sie)
        ranks = saved("history-results-serverless.json")["results"]
        self.assertIn(f"<strong>{percent(ranks['bm25']['recall@1'])}</strong> <span>Keyword search", page)
        self.assertIn(f"<strong>{percent(ranks['sieDense+Qwen/Qwen3-Reranker-0.6B']['recall@1'])}</strong> <span>Landmark with Superlinked SIE", page)


def _pixel(png):
    """The colour of a one-pixel PNG, read with the standard library."""
    import struct
    import zlib
    data, at = b"", 8
    while at < len(png):
        length, kind = struct.unpack(">I4s", png[at:at + 8])
        if kind == b"IDAT":
            data += png[at + 8:at + 8 + length]
        at += 12 + length
    return tuple(zlib.decompress(data)[1:4])


class SeeItTests(unittest.TestCase):
    PAGE = '<!doctype html><html><body style="margin:0"><div style="width:40px;height:40px;background:#f00"></div></body></html>'

    def test_the_filter_goes_inside_the_copy(self):
        from landmark.server import see_through
        shown = see_through(self.PAGE, "deuteranopia")
        self.assertIn('id="landmark-see-filter"', shown)
        self.assertLess(shown.index("landmark-see-filter"), shown.index("</body>"))
        self.assertIn("blur(2.5px)", see_through(self.PAGE, "blur"))
        self.assertEqual(see_through(self.PAGE, "designed"), self.PAGE)
        self.assertEqual(see_through(self.PAGE, '"><script>'), self.PAGE)

    @unittest.skipUnless(__import__("os").getenv("LANDMARK_TEST_CHROMIUM") == "1", "set LANDMARK_TEST_CHROMIUM=1 for real Chromium checks")
    def test_red_really_changes_inside_a_sandboxed_frame(self):
        # Chrome ignores an SVG filter set on a frame from outside, which made every colour view
        # look the same. Inside the copy, pure red must turn olive for red-green colour blindness.
        import base64
        from playwright.sync_api import sync_playwright
        from landmark.server import see_through
        from landmark.browser import launch
        with sync_playwright() as playwright:
            browser = launch(playwright)
            try:
                page = browser.new_page()
                for mode, red in (("designed", True), ("deuteranopia", False)):
                    source = base64.b64encode(see_through(self.PAGE, mode).encode()).decode()
                    page.set_content(f'<body style="margin:0"><iframe sandbox src="data:text/html;base64,{source}" style="border:0;display:block"></iframe></body>')
                    page.wait_for_timeout(300)
                    r, g, b = _pixel(page.screenshot(clip={"x": 18, "y": 18, "width": 1, "height": 1}))
                    self.assertEqual(r > 200 and g < 60, red, (mode, r, g, b))
            finally:
                browser.close()
