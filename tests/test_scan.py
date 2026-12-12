import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from landmark import scan
from landmark.library import Library
from landmark.storage import RunStore
from landmark.workflow import Workflow, WorkflowError, load_cases


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = (ROOT / "web/samples/newsletter.html").read_text()


def field(index, label="", named=False, **extra):
    return {"index": index, "tag": "input", "type": "text", "id": "", "name": None, "placeholder": None,
            "label": label, "named": named, "snippet": "<input>", **extra}


def state(fields, **audit):
    return {"audit": {"fields": fields, "images": [], "links": [], "contrast": [], "lang": "en", **audit},
            "name": {"buttons": 0, "unnamed": 0}}


class LabelPlanTests(unittest.TestCase):
    def test_connects_a_visible_label_written_before_its_field(self):
        source = '<form><label>Full name</label><input type="text" name="name"></form>'
        findings, patched, details = scan.plan(source, state([field(0)]), [])
        self.assertEqual(patched, '<form><label for="full-name">Full name</label>'
                                  '<input type="text" name="name" id="full-name"></form>')
        self.assertEqual(details["labels"], {"0": "Full name"})
        self.assertIn("fix", findings[0])

    def test_reuses_an_existing_id_and_keeps_self_closing_tags_valid(self):
        source = '<form><label>Email</label><input type="email" id="email" /><label>Phone</label><input type="tel" /></form>'
        _, patched, _ = scan.plan(source, state([field(0), field(1)]), [])
        self.assertEqual(patched, '<form><label for="email">Email</label><input type="email" id="email" />'
                                  '<label for="phone">Phone</label><input type="tel" id="phone" /></form>')

    def test_connects_labels_written_after_their_choices(self):
        source = '<p><input type="radio"><label>Yes</label><input type="radio"><label>No</label></p>'
        _, patched, details = scan.plan(source, state([field(0), field(1)]), [])
        self.assertEqual(details["labels"], {"0": "Yes", "1": "No"})
        self.assertIn('<input type="radio" id="yes"><label for="yes">', patched)

    def test_a_label_between_two_fields_is_never_guessed(self):
        source = '<p><input type="text"><label>Name</label><input type="text"></p>'
        findings, patched, _ = scan.plan(source, state([field(0), field(1)]), [])
        self.assertIsNone(patched)
        self.assertIn("could belong to another field", findings[0]["person"])

    def test_new_ids_never_collide_with_existing_ones(self):
        source = '<div id="name"></div><form><label>Name</label><input type="text"></form>'
        _, patched, _ = scan.plan(source, state([field(0)]), [])
        self.assertIn('<label for="name-2">Name</label><input type="text" id="name-2">', patched)

    def test_only_fields_the_browser_confirmed_unnamed_are_edited(self):
        source = '<form><label>Name</label><input type="text"><label>City</label><input type="text"></form>'
        _, patched, details = scan.plan(source, state([field(0, label="Name"), field(1)]), [])
        self.assertNotIn('for="name"', patched)
        self.assertEqual(details["labels"], {"1": "City"})

    def test_a_field_without_a_visible_label_is_left_for_a_person(self):
        source = '<form><input type="text" placeholder="Postcode"></form>'
        findings, patched, _ = scan.plan(source, state([field(0, placeholder="Postcode")]), [])
        self.assertIsNone(patched)
        self.assertIn("person", findings[0])
        self.assertIn("Postcode", findings[0]["detail"])
        self.assertEqual(findings[0]["title"], "A form field has only a placeholder")

    def test_never_guesses_names_for_images_links_buttons_colors_or_language(self):
        findings, patched, _ = scan.plan("<main></main>", {
            "audit": {"fields": [], "images": [{"index": 0, "snippet": "<img>"}],
                      "links": [{"index": 2, "snippet": "<a>"}], "lang": "",
                      "contrast": [{"index": 4, "text": "faint", "ratio": 2.3, "needed": 4.5, "snippet": "<p>"}]},
            "name": {"buttons": 1, "unnamed": 1}}, ["name"])
        self.assertIsNone(patched)
        self.assertEqual({finding["kind"] for finding in findings}, {"image", "link", "button", "lang", "contrast"})
        self.assertTrue(all("person" in finding and "fix" not in finding for finding in findings))


class HeadingRuleTests(unittest.TestCase):
    def test_a_title_before_every_form_is_promoted_even_with_a_second_form(self):
        from landmark.repairs import propose_repairs
        source = ('<main><div><h2>Checkout form</h2></div><form class="promo"><input></form>'
                  '<form><input></form></main>')
        self.assertIn('<h1 class="h2">Checkout form</h1>', propose_repairs(source)["heading"])

    def test_a_form_before_the_title_still_blocks_the_fix(self):
        from landmark.repairs import propose_repairs
        source = '<main><form><input></form><h2>Checkout form</h2><form><input></form></main>'
        self.assertIsNone(propose_repairs(source).get("heading"))


class PageImportTests(unittest.TestCase):
    def test_accepts_a_real_page_with_styles_images_and_links(self):
        with TemporaryDirectory() as directory:
            entry = Library(directory).add_page({"title": "Newsletter", "filename": "newsletter.html", "html": SAMPLE})
        self.assertEqual((entry["kind"], entry["component"]), ("page", "Your page"))
        self.assertNotIn("savedFrom", entry)

    def test_remembers_where_a_saved_real_site_came_from(self):
        sample = Path(__file__).resolve().parents[1] / "web" / "samples" / "gov-uk.html"
        with TemporaryDirectory() as directory:
            entry = Library(directory).add_page({"title": "GOV.UK", "filename": "gov-uk.html",
                                                 "html": sample.read_text(encoding="utf-8")})
        self.assertEqual((entry["savedFrom"], entry["savedOn"]), ("https://www.gov.uk/", "2026-12-12"))

    def test_refuses_anything_that_runs_code(self):
        pages = ['<script>alert(1)</script>', '<button onclick="go()">Go</button>',
                 '<a href="javascript:go()">Go</a>', '<iframe src="https://example.com"></iframe>']
        with TemporaryDirectory() as directory:
            library = Library(directory)
            for html in pages:
                with self.subTest(html=html), self.assertRaises(ValueError):
                    library.add_page({"title": "Page", "filename": "page.html", "html": html})


@unittest.skipUnless(os.getenv("LANDMARK_TEST_CHROMIUM") == "1", "set LANDMARK_TEST_CHROMIUM=1 for real Chromium checks")
class ChromiumPageCheckTests(unittest.TestCase):
    def check(self, html):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        library = Library(directory.name)
        workflow = Workflow(RunStore(directory.name), load_cases(ROOT / "cases"), library=library)
        case = library.add_page({"title": "Newsletter", "filename": "newsletter.html", "html": html})
        return workflow, workflow.scan_page(case["id"])

    def test_finds_fixes_and_proves_the_sample_page(self):
        workflow, run = self.check(SAMPLE)
        self.assertEqual(run["status"], "proposed")
        kinds = sorted(finding["kind"] for finding in run["findings"])
        self.assertEqual(kinds, ["contrast", "contrast", "heading", "image", "label", "label", "label", "lang", "link", "placeholder"])
        self.assertEqual(sum("fix" in finding for finding in run["findings"]), 4)
        verified = workflow.approve(run["id"], run["digest"])
        self.assertEqual(verified["status"], "verified", verified["after"])
        self.assertTrue(all(check["passed"] for check in verified["after"]))
        fixed = workflow.get_source(run["id"])
        self.assertIn('<label for="full-name">Full name</label>', fixed)
        self.assertIn('<select name="genre" id="favourite-genre">', fixed)
        markdown = workflow.pull_request(run["id"])
        self.assertIn("## Still needs a person", markdown)
        self.assertIn("An image has no description", markdown)

    def test_the_fresh_browser_rejects_a_fix_that_changes_how_the_page_looks(self):
        # Without a .h2 rule, promoting the title to h1 would make it bigger. The recheck must catch it.
        html = SAMPLE.replace("h2, .h2 {", "h2 {")
        workflow, run = self.check(html)
        failed = workflow.approve(run["id"], run["digest"])
        self.assertEqual(failed["status"], "failed")
        self.assertFalse(next(check for check in failed["after"] if check["label"] == "Title typography")["passed"])
        self.assertIsNone(workflow.store.source(run["id"]))

    def test_names_from_inside_a_link_and_screen_reader_only_text_are_not_problems(self):
        html = ('<!doctype html><html lang="en"><head><title>Votes</title><style>'
                '.sr { text-indent: -5000px; overflow: hidden; width: 40px; color: #ccc; background: #fff; }'
                '</style></head><body><main><h1>Votes</h1>'
                '<a href="vote"><div title="upvote" style="width:10px;height:10px;background:#999"></div></a>'
                '<button class="sr" type="submit">Search</button></main></body></html>')
        _, run = self.check(html)
        self.assertEqual(run["status"], "clean", run["findings"])

    def test_real_site_copies_are_accepted_and_checked(self):
        for name, expected in [("gov-uk.html", "clean"), ("aakanksha-portfolio.html", "blocked")]:
            with self.subTest(name=name):
                workflow, run = self.check((ROOT / "web/samples" / name).read_text(encoding="utf-8"))
                self.assertEqual(run["status"], expected, [f["title"] for f in run.get("findings", [])])
                report = workflow.report(run["id"])
                self.assertIn("# Accessibility report:", report)
                self.assertIn("## What to fix" if expected == "blocked" else "**No problems found.**", report)

    def test_real_sites_with_safe_fixes_go_all_the_way_to_a_pull_request(self):
        for name, fixes in [("bootstrap-checkout.html", 1), ("semantic-ui-forms.html", 85)]:
            with self.subTest(name=name):
                workflow, run = self.check((ROOT / "web/samples" / name).read_text(encoding="utf-8"))
                self.assertEqual(run["status"], "proposed")
                self.assertEqual(sum("fix" in finding for finding in run["findings"]), fixes)
                verified = workflow.approve(run["id"], run["digest"])
                self.assertEqual(verified["status"], "verified", [c for c in verified["after"] if not c["passed"]])
                self.assertIn("## Still needs a person", workflow.pull_request(run["id"]))

    def test_accepted_suggestions_are_tried_approved_and_proven(self):
        workflow, run = self.check(SAMPLE)
        choices = {finding["key"]: finding["suggestion"]["value"] for finding in run["findings"]
                   if finding.get("suggestion", {}).get("value")}
        self.assertGreaterEqual(len(choices), 4)
        choices[next(finding["key"] for finding in run["findings"] if finding["kind"] == "image")] = "Riverside Library"
        proposed = workflow.apply_suggestions(run["id"], choices)
        self.assertEqual((proposed["status"], proposed["basedOn"]), ("proposed", run["id"]))
        self.assertIsNone(workflow.store.source(proposed["id"]))
        verified = workflow.approve(proposed["id"], proposed["digest"])
        self.assertEqual(verified["status"], "verified", [check for check in verified["after"] if not check["passed"]])
        self.assertIn('alt="Riverside Library"', workflow.get_source(proposed["id"]))
        self.assertEqual(verified["findingsAfter"], [])
        self.assertEqual(verified["axe"]["after"]["violations"], [])

    def test_values_that_were_never_offered_or_are_not_safe_are_refused(self):
        workflow, run = self.check(SAMPLE)
        lang = next(finding["key"] for finding in run["findings"] if finding["kind"] == "lang")
        for choices in ({}, {"made-up": "x"}, {lang: "not a language!"}, {lang: 3}):
            with self.subTest(choices=choices), self.assertRaises(WorkflowError):
                workflow.apply_suggestions(run["id"], choices)

    def test_a_color_the_stylesheet_insists_on_is_still_changed(self):
        html = ('<!doctype html><html lang="en"><head><title>T</title><style>p { color: #aaa !important }</style></head>'
                '<body><h1>T</h1><p>Faint words</p></body></html>')
        workflow, run = self.check(html)
        proposed = workflow.apply_suggestions(run["id"], {run["findings"][0]["key"]: "#555555"})
        self.assertEqual(workflow.approve(proposed["id"], proposed["digest"])["status"], "verified")

    def test_a_chosen_value_that_does_not_work_is_left_out(self):
        html = '<!doctype html><html lang="en"><head><title>T</title></head><body><h1>T</h1><p style="color:#aaa">Faint</p></body></html>'
        workflow, run = self.check(html)
        tried = workflow.apply_suggestions(run["id"], {run["findings"][0]["key"]: "#bbbbbb"})
        self.assertEqual(tried["status"], "blocked")
        self.assertIn("Landmark tried", tried["findings"][0]["person"])

    def test_pages_with_code_and_websites_are_reported_on_and_never_edited(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        site = {"url": "https://shop.example/", "title": "Shop", "html": SAMPLE}
        workflow = Workflow(RunStore(directory.name), load_cases(ROOT / "cases"), library=Library(directory.name),
                            fetch_page=lambda address: site)
        _, copied = workflow.check_page({"title": "Mine", "filename": "a.html", "html": SAMPLE + "<script>x()</script>"})
        case, fetched = workflow.check_url("https://shop.example/")
        self.assertEqual(case["savedFrom"], "https://shop.example/")
        for run in (copied, fetched):
            self.assertEqual((run["status"], run["diff"], run["digest"]), ("reported", None, None))
            self.assertIn("Recommended:", workflow.report(run["id"]))
            with self.assertRaises(WorkflowError):
                workflow.apply_suggestions(run["id"], {"lang": "en"})
            with self.assertRaises(WorkflowError):
                workflow.approve(run["id"], "a" * 64)

    def test_colors_are_not_judged_without_the_page_s_stylesheets(self):
        html = ('<!doctype html><html lang="en"><head><title>T</title><link rel="stylesheet" href="a.css"></head>'
                '<body><h1>T</h1><p style="color:#aaa">Faint</p></body></html>')
        _, run = self.check(html)
        self.assertEqual((run["status"], run["stylesMissing"]), ("clean", True))

    def test_a_label_is_only_connected_to_the_field_written_right_after_it(self):
        html = ('<!doctype html><html lang="en"><head><title>Form</title></head><body><main><h1>Form</h1>'
                '<form><p><label>Name</label> <span>note</span> <input type="text" name="n"></form></main></body></html>')
        _, run = self.check(html)
        self.assertEqual(run["status"], "blocked")
        self.assertTrue(all("person" in finding for finding in run["findings"]))


if __name__ == "__main__":
    unittest.main()
