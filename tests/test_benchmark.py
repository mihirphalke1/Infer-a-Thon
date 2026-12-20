import copy
import json
import unittest

from landmark import axe, benchmark


class BenchmarkTests(unittest.TestCase):
    def test_disconnecting_labels_keeps_the_answers_and_leaves_wrapped_labels(self):
        html = ('<label for="a">Name</label><input id="a"><label for="b">Email</label><input id="b">'
                '<label>Wrapped <input></label><label for="gone">Nothing</label>')
        broken, answers = benchmark.disconnect_labels(html)
        self.assertEqual(answers, {0: ["Name"], 1: ["Email"]})
        self.assertNotIn('for="a"', broken)
        self.assertIn('for="gone"', broken)

    def test_a_worse_score_is_reported(self):
        recorded = json.loads(benchmark.RECORDED.read_text())
        self.assertEqual(benchmark.regressions(recorded, recorded), [])
        worse = copy.deepcopy(recorded)
        worse["finding"]["landmark"]["falseAlarms"] += 1
        worse["fixing"]["wrong"] += 1
        self.assertEqual(len(benchmark.regressions(worse, recorded)), 2)

    def test_the_saved_results_match_the_saved_inputs(self):
        recorded = json.loads(benchmark.RECORDED.read_text())
        cases = json.loads((benchmark.DATA / "act-cases.json").read_text())["cases"]
        self.assertEqual(recorded["finding"]["cases"] + recorded["finding"]["skippedScripts"], len(cases))
        self.assertEqual(len(recorded["fixing"]["pages"]), len(list((benchmark.DATA / "pages").glob("*.html"))))
        self.assertEqual(recorded["axe"], axe.VERSION)

    def test_a_failed_live_run_says_so(self):
        def broken(progress):
            raise RuntimeError("no browser")
        live = benchmark.Live(broken)
        with self.assertLogs(level="ERROR"):
            live._work()
        self.assertEqual(live.status()["state"], "failed")


if __name__ == "__main__":
    unittest.main()
