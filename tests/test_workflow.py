import copy
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
import unittest.mock
from unittest.mock import Mock

from landmark.browser import BrowserUnavailable, inspect
from landmark.library import Library
from landmark.repairs import propose_repairs
from landmark.storage import RunStore
from landmark.workflow import Workflow, WorkflowError, load_cases


ROOT = Path(__file__).resolve().parents[1]


def ranking(playbook):
    return {"mode": "live", "model": "test-double", "rankings": [
        {"id": playbook, "title": playbook, "score": 0.82},
    ]}


def heading_browser_state(repaired=False):
    return {
        "heading": {
            "title": {"tag": "h1" if repaired else "h2", "text": "My form", "id": "", "typography": ["24px"]},
            "forms": 1, "namedTitle": True, "controls": [{"name": "example"}], "otherHeadings": [],
            "levelOne": int(repaired), "mainLevelOne": int(repaired), "mainLevelTwo": int(not repaired),
        },
        "current": {"isLink": False},
        "disabled": {"isTab": False},
        "name": {"buttons": 0, "unnamed": 0},
    }


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = RunStore(directory.name)
        self.library = Library(directory.name)
        self.cases = load_cases(ROOT / "cases")

    def workflow(self, rank=ranking("heading"), inspector=None):
        if inspector is None:
            inspector = Mock(side_effect=[heading_browser_state(), heading_browser_state(repaired=True)])
        return Workflow(self.store, self.cases, library=self.library, rank_report=lambda report: rank,
                        get_engine_info=lambda: {"mode": "live"}, inspect_source=inspector)

    def test_approval_requires_bound_digest_and_is_idempotent(self):
        workflow = self.workflow()
        proposal = workflow.analyze("checkout")
        self.assertEqual(proposal["status"], "proposed")
        self.assertIn('+    <h1 class="h2">Checkout form</h1>', proposal["diff"])
        self.assertIsNone(self.store.source(proposal["id"]))
        with self.assertRaisesRegex(WorkflowError, "digest does not match"):
            workflow.approve(proposal["id"], "a" * 64)
        self.assertEqual(workflow.inspect_source.call_count, 1)

        verified = workflow.approve(proposal["id"], proposal["digest"])
        self.assertEqual(verified["status"], "verified")
        self.assertTrue(all(check["passed"] for check in verified["after"]))
        self.assertEqual(workflow.get_source(verified["id"]), propose_repairs(self.cases["checkout"]["html"])["heading"])
        self.assertEqual(workflow.approve(proposal["id"], proposal["digest"]), verified)
        self.assertEqual(workflow.inspect_source.call_count, 2)
        self.assertEqual(RunStore(self.store.path.parent).get(proposal["id"])[0], verified)

    def test_model_disagreement_holds_reproduced_issue(self):
        run = self.workflow(rank=ranking("current")).analyze("checkout", "The current page seems wrong.")
        self.assertEqual(run["status"], "blocked")
        self.assertFalse(run["before"][0]["passed"])
        self.assertIsNone(run["digest"])
        self.assertIsNone(run["diff"])

    def test_verification_failure_discards_changed_source(self):
        changed = copy.deepcopy(heading_browser_state(repaired=True))
        changed["heading"]["controls"] = []
        inspector = Mock(side_effect=[heading_browser_state(), changed])
        workflow = self.workflow(inspector=inspector)
        proposed = workflow.analyze("checkout")
        failed = workflow.approve(proposed["id"], proposed["digest"])
        self.assertEqual(failed["status"], "failed")
        self.assertFalse(failed["after"][2]["passed"])
        self.assertIsNone(self.store.source(proposed["id"]))

    def test_browser_failure_yields_no_proposal(self):
        inspector = Mock(side_effect=BrowserUnavailable("Browser unavailable."))
        run = self.workflow(inspector=inspector).analyze("checkout")
        self.assertEqual(run["status"], "failed")
        self.assertIsNone(run["digest"])

    def test_see_it_shows_the_checked_page_and_after_approval_the_fixed_one(self):
        workflow = self.workflow()
        proposal = workflow.analyze("checkout")
        self.assertEqual(workflow.view(proposal["id"]), self.cases["checkout"]["html"])
        with self.assertRaises(WorkflowError) as refused:
            workflow.view(proposal["id"], after=True)
        self.assertEqual(refused.exception.status, 409)
        workflow.approve(proposal["id"], proposal["digest"])
        self.assertIn("<h1", workflow.view(proposal["id"], after=True))
        with self.assertRaises(WorkflowError):
            workflow.view("not-a-run")

    def test_reading_the_words_never_asks_for_speech(self):
        workflow = self.workflow()
        run = workflow.analyze("checkout")
        workflow._entry = lambda run_id: ({**run, "screenReader": {"before": '- heading "Checkout form" [level=2]'}}, None)
        with unittest.mock.patch("landmark.speech.speak") as speak:
            text, audio = workflow.listen(run["id"], "before", speak=False)
        speak.assert_not_called()
        self.assertIn("Checkout form", text)
        self.assertIsNone(audio)

    def test_speech_that_failed_is_tried_again_and_speech_that_worked_is_kept(self):
        workflow = self.workflow()
        run = workflow.analyze("checkout")
        workflow._entry = lambda run_id: ({**run, "screenReader": {"before": '- heading "Checkout form" [level=2]'}}, None)
        with unittest.mock.patch("landmark.speech.speak", side_effect=[RuntimeError("too big"), b"RIFF"]) as speak:
            self.assertIsNone(workflow.listen(run["id"], "before")[1])
            self.assertEqual(workflow.listen(run["id"], "before")[1], b"RIFF")
            self.assertEqual(workflow.listen(run["id"], "before")[1], b"RIFF")
        self.assertEqual(speak.call_count, 2)

    def test_a_capture_reads_stylesheets_the_bookmark_could_not_and_names_the_rest(self):
        workflow = self.workflow(inspector=Mock(return_value={"audit": {}, **heading_browser_state(repaired=True)}))
        workflow._observe = lambda run, source, observed: observed
        workflow.second_opinion = lambda *args, **kwargs: None
        page = ('<!doctype html><html lang="en"><head><title>Shop</title>'
                '<link rel="stylesheet" href="/own.css"><link rel="stylesheet" href="https://cdn.example.com/nav.css">'
                '<link rel="stylesheet" href="https://cdn.example.com/gone.css"></head><body><h1>Shop</h1></body></html>')
        asked = []

        def fetch(addresses):
            asked.extend(addresses)
            return {"https://cdn.example.com/nav.css": ".nav { color: white }"}

        with unittest.mock.patch("landmark.stylesheets.fetch", fetch):
            case, run = workflow.check_capture({"url": "https://shop.example.com/", "html": page,
                                                "styles": {"https://shop.example.com/own.css": "h1 { color: navy }"}})
        self.assertEqual(asked, ["https://cdn.example.com/nav.css", "https://cdn.example.com/gone.css"])
        self.assertIn("h1 { color: navy }", case["html"])
        self.assertIn(".nav { color: white }", case["html"])
        self.assertIn('<link rel="stylesheet" href="https://cdn.example.com/gone.css">', case["html"])
        self.assertEqual(run["stylesMissing"], 1)
        self.assertTrue(any("read 1 from its public address" in event["detail"] for event in run["events"]))

    def test_the_bookmarks_own_note_is_not_part_of_the_page(self):
        workflow = self.workflow(inspector=Mock(return_value={"audit": {}, **heading_browser_state(repaired=True)}))
        workflow._observe = lambda run, source, observed: observed
        workflow.second_opinion = lambda *args, **kwargs: None
        page = ('<!doctype html><html lang="en"><head><title>Shop</title></head><body><h1>Shop</h1>'
                '<div id="landmark-capture-note" role="status" style="position:fixed">Landmark is reading this page…</div>'
                '</body></html>')
        case, _ = workflow.check_capture({"url": "https://shop.example.com/", "html": page})
        self.assertNotIn("landmark-capture-note", case["html"])
        self.assertIn("<h1>Shop</h1>", case["html"])

    def test_marks_from_the_persons_own_extensions_are_not_part_of_the_page(self):
        workflow = self.workflow(inspector=Mock(return_value={"audit": {}, **heading_browser_state(repaired=True)}))
        workflow._observe = lambda run, source, observed: observed
        workflow.second_opinion = lambda *args, **kwargs: None
        page = ('<!doctype html><html lang="en"><head><title>Shop</title></head><body data-gr-ext-installed="">'
                '<h1>Shop</h1><input name="email" placeholder="Email" data-dashlane-rid="b8406d01"'
                ' data-dashlane-classification="email"><grammarly-desktop-integration></grammarly-desktop-integration>'
                '</body></html>')
        case, _ = workflow.check_capture({"url": "https://shop.example.com/", "html": page})
        for mark in ("dashlane", "data-gr-", "grammarly"):
            self.assertNotIn(mark, case["html"])
        self.assertIn('placeholder="Email"', case["html"])

    def test_a_capture_needs_an_address_and_html(self):
        workflow = self.workflow()
        for payload in (None, {"url": "https://example.com/"}, {"url": "file:///etc/passwd", "html": "<p>x</p>"},
                        {"url": "javascript:alert(1)", "html": "<p>x</p>"}):
            with self.assertRaises(WorkflowError) as refused:
                workflow.check_capture(payload)
            self.assertEqual(refused.exception.status, 400)

    def test_parallel_approvals_publish_one_proof(self):
        ready = Barrier(2, timeout=5)

        def inspector(source):
            repaired = "<h1" in source
            if repaired:
                ready.wait()
            return heading_browser_state(repaired=repaired)

        workflow = self.workflow(inspector=inspector)
        proposed = workflow.analyze("checkout")
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: workflow.approve(proposed["id"], proposed["digest"]), [0, 1]))
        self.assertEqual(outcomes[0], outcomes[1])
        self.assertEqual(outcomes[0]["status"], "verified")
        self.assertEqual(sum(event["tool"] == "Workspace" for event in outcomes[0]["events"]), 1)

    def test_imported_case_is_resolved_from_library_and_keeps_its_bytes(self):
        source = '<main><h2 title="class=ignored" class="primary">My form</h2><form></form></main>'
        case = self.library.add({"title": "Local example", "report": "Missing heading", "filename": "local.html", "html": source})
        workflow = self.workflow()
        run = workflow.analyze(case["id"])
        self.assertEqual(workflow.workspace()["cases"][-1], case)
        self.assertEqual(run["status"], "proposed")
        self.assertIn("\\ No newline at end of file", run["diff"])
        workflow.approve(run["id"], run["digest"])
        self.assertEqual(workflow.get_source(run["id"]), source.replace("h2 title", "h1 title")
                         .replace('"primary"', '"primary h2"').replace("</h2>", "</h1>"))
        self.assertEqual(self.library.list()[0]["html"], source)


@unittest.skipUnless(os.getenv("LANDMARK_TEST_CHROMIUM") == "1", "set LANDMARK_TEST_CHROMIUM=1 for real Chromium checks")
class ChromiumTests(unittest.TestCase):
    def test_replays_all_fixtures_in_real_chromium(self):
        cases = load_cases(ROOT / "cases")
        by_report = {cases[case]["report"]: playbook for case, playbook in {
            "checkout": "heading", "pagination": "current", "navigation": "disabled", "ambiguous": "name",
        }.items()}
        with TemporaryDirectory() as directory:
            workflow = Workflow(RunStore(directory), cases, rank_report=lambda report: ranking(by_report[report]),
                                get_engine_info=lambda: {"mode": "live"})
            for case in cases:
                with self.subTest(case=case):
                    run = workflow.analyze(case)
                    self.assertFalse(run["before"][0]["passed"])
                    if case == "ambiguous":
                        self.assertEqual(run["status"], "blocked")
                        self.assertIsNone(run["diff"])
                    else:
                        self.assertEqual(run["status"], "proposed")
                        verified = workflow.approve(run["id"], run["digest"])
                        self.assertEqual(verified["status"], "verified", verified["after"])
                        self.assertTrue(all(check["passed"] for check in verified["after"]))

    def test_hidden_names_and_nonunique_responsive_tabs_hold(self):
        cases = load_cases(ROOT / "cases")
        heading = cases["checkout"]["html"].replace(
            "<h2>Checkout form</h2>", '<h2><span aria-hidden="true">Checkout form</span></h2>')
        unrelated = cases["checkout"]["html"].replace(
            "<h2>Checkout form</h2>", "<p>Checkout form</p><aside><h2>Coupon policy</h2></aside>")
        navigation = cases["navigation"]["html"]
        extra = '<div hidden><a class="nav-link disabled" role="tab" href="#">Copy</a></div>'
        single = ('<div role="tablist"><a role="tab" class="nav-link disabled" href="#">Off</a></div>'
                  '<div role="tablist"><a role="tab" href="#">Elsewhere</a></div>')
        scenarios = [("checkout", heading, "heading"), ("checkout", unrelated, "heading"),
                     ("navigation", navigation + extra, "disabled"),
                     ("navigation", single, "disabled")]
        with TemporaryDirectory() as directory:
            for case_id, html, playbook in scenarios:
                workflow = Workflow(RunStore(directory), cases, rank_report=lambda _, key=playbook: ranking(key),
                                    get_engine_info=lambda: {"mode":"live"})
                run = workflow.analyze(case_id, source=html)
                self.assertEqual(run["status"], "blocked")
                self.assertIsNone(run["digest"])

    def test_inspection_suppresses_embedded_scripts(self):
        result = inspect('<button>Save</button><script>document.querySelector("button").textContent = ""</script>')
        self.assertEqual(result["name"], {"buttons": 1, "unnamed": 0})
