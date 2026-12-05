import copy
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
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
