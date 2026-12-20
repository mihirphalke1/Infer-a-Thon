"""Agreement gate, screen-reader outline, upstream audit and pull request bundle."""

import copy
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from landmark import upstream
from landmark.library import Library
from landmark.repairs import propose_repairs
from landmark.storage import RunStore
from landmark.workflow import Workflow, WorkflowError, _unified_diff, load_cases

from test_workflow import heading_browser_state, ranking


ROOT = Path(__file__).resolve().parents[1]
PLAYBOOKS = {"checkout": "heading", "pagination": "current", "navigation": "disabled"}


def with_outline(state, outline):
    state = copy.deepcopy(state)
    state["outline"] = outline
    return state


class ProofFeatureTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = RunStore(directory.name)
        self.cases = load_cases(ROOT / "cases")

    def workflow(self, rank=ranking("heading"), inspector=None):
        if inspector is None:
            inspector = Mock(side_effect=[
                with_outline(heading_browser_state(), '- heading "My form" [level=2]'),
                with_outline(heading_browser_state(repaired=True), '- heading "My form" [level=1]'),
            ])
        return Workflow(self.store, self.cases, library=Library(self.store.path.parent),
                        rank_report=lambda report: rank, get_engine_info=lambda: {"mode": "live"},
                        inspect_source=inspector)

    def test_gate_records_three_agreeing_signals(self):
        run = self.workflow().analyze("checkout")
        gate = run["gate"]
        self.assertTrue(gate["agreed"])
        self.assertEqual([gate[key]["found"] for key in ("sie", "chromium", "source")],
                         [["heading"], ["heading"], ["heading"]])

    def test_gate_shows_which_signal_disagrees(self):
        run = self.workflow(rank=ranking("current")).analyze("checkout", "The current page is wrong.")
        gate = run["gate"]
        self.assertFalse(gate["agreed"])
        self.assertEqual(gate["sie"]["found"], ["current"])
        self.assertEqual(gate["chromium"]["found"], ["heading"])
        self.assertEqual(run["status"], "blocked")

    def test_screen_reader_outline_is_kept_before_and_after(self):
        workflow = self.workflow()
        run = workflow.analyze("checkout")
        self.assertEqual(run["screenReader"], {"before": '- heading "My form" [level=2]', "after": None})
        verified = workflow.approve(run["id"], run["digest"])
        self.assertEqual(verified["screenReader"]["after"], '- heading "My form" [level=1]')

    def test_verified_run_is_audited_against_the_merged_fix(self):
        workflow = self.workflow()
        run = workflow.analyze("checkout")
        self.assertIsNone(run["upstream"], "the merged fix must not be visible before verification")
        verified = workflow.approve(run["id"], run["digest"])
        audit = verified["upstream"]
        self.assertEqual((audit["pr"], audit["matched"], audit["total"], audit["identical"]), (40619, 2, 2, True))
        self.assertIn("Audit", [event["tool"] for event in verified["events"]])

    def test_failed_verification_is_not_audited(self):
        changed = copy.deepcopy(heading_browser_state(repaired=True))
        changed["heading"]["controls"] = []
        workflow = self.workflow(inspector=Mock(side_effect=[heading_browser_state(), changed]))
        run = workflow.analyze("checkout")
        self.assertIsNone(workflow.approve(run["id"], run["digest"])["upstream"])

    def test_pull_request_bundle_only_for_verified_runs(self):
        workflow = self.workflow()
        run = workflow.analyze("checkout")
        with self.assertRaisesRegex(WorkflowError, "Only a verified run"):
            workflow.pull_request(run["id"])
        workflow.approve(run["id"], run["digest"])
        markdown = workflow.pull_request(run["id"])
        self.assertIn("# Fix: Missing checkout heading", markdown)
        self.assertIn('+    <h1 class="h2">Checkout form</h1>', markdown)
        self.assertIn("4 of 4 checks passed", markdown)
        self.assertIn("identical to the change Bootstrap merged", markdown)
        self.assertIn(run["digest"], markdown)


class UpstreamAuditTests(unittest.TestCase):
    def test_indentation_only_changes_are_ignored(self):
        diff = "--- a/x\n+++ b/x\n-  <div>\n+    <div>\n-<a>\n+<a aria-disabled=\"true\">\n"
        self.assertEqual(upstream.changed_lines(diff), (['<a aria-disabled="true">'], ["<a>"]))

    def test_every_bundled_repair_is_identical_to_the_merged_fix(self):
        cases = load_cases(ROOT / "cases")
        for case, playbook in PLAYBOOKS.items():
            with self.subTest(case=case):
                source = cases[case]["html"]
                diff = _unified_diff(source, propose_repairs(source)[playbook], cases[case]["sourcePath"])
                audit = upstream.audit(case, diff)
                self.assertTrue(audit["identical"], audit)
                self.assertEqual(audit["pr"], cases[case]["pr"])

    def test_cases_without_a_merged_fix_have_no_audit(self):
        self.assertIsNone(upstream.audit("ambiguous", "+<button>"))


@unittest.skipUnless(os.getenv("LANDMARK_TEST_CHROMIUM") == "1", "set LANDMARK_TEST_CHROMIUM=1 for real Chromium checks")
class ChromiumOutlineTests(unittest.TestCase):
    def test_outline_shows_what_assistive_technology_gets(self):
        from landmark.browser import inspect
        cases = load_cases(ROOT / "cases")
        expected = {
            "checkout": ('heading "Checkout form" [level=2]', 'heading "Checkout form" [level=1]'),
            "pagination": ('link "2"', 'link "2" [current=page]'),
            "navigation": ('tab "Disabled"', 'tab "Disabled" [disabled]'),
        }
        for case, (before, after) in expected.items():
            with self.subTest(case=case):
                source = cases[case]["html"]
                old = inspect(source)["outline"].splitlines()
                new = inspect(propose_repairs(source)[PLAYBOOKS[case]])["outline"].splitlines()
                self.assertIn(before, [line.strip("- :") for line in old])
                self.assertIn(after, [line.strip("- :") for line in new])
        self.assertIn("button", inspect(cases["ambiguous"]["html"])["outline"])
