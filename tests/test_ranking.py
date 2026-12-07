from copy import deepcopy
import json
import os
from unittest import TestCase, mock

from landmark import ranking


class RankingTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cases_path = ranking.ROOT / "cases" / "catalog.json"
        cls.reports = {case["id"]: case["report"] for case in json.loads(cases_path.read_text(encoding="utf-8"))}

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {ranking.SIE_ENV: "", "SIE_API_KEY": ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_catalog_reports_replay_the_expected_rankings(self):
        self.assertEqual(ranking.engine_info()["mode"], "recorded")
        expected = {"checkout": "heading", "pagination": "current", "navigation": "disabled", "ambiguous": "name"}
        for case_id, winner in expected.items():
            with self.subTest(case_id=case_id):
                result = ranking.rank(self.reports[case_id])
                self.assertEqual(result["mode"], "recorded")
                self.assertEqual(result["model"], ranking.MODEL)
                self.assertEqual(result["rankings"][0]["id"], winner)
                self.assertCountEqual([item["id"] for item in result["rankings"]], ranking.candidate_ids())

    def test_unreachable_live_endpoint_is_reported_unavailable(self):
        with mock.patch.dict(os.environ, {ranking.SIE_ENV: "http://127.0.0.1:8080"}):
            with mock.patch("http.client.HTTPConnection.request", side_effect=ConnectionRefusedError):
                self.assertEqual(ranking.engine_info()["mode"], "unavailable")

    def test_modified_query_has_no_recorded_scores(self):
        for report in ("", "Unseen report", self.reports["checkout"] + " "):
            with self.subTest(report=report):
                self.assertEqual(ranking.rank(report)["mode"], "unavailable")
                self.assertEqual(ranking.rank(report)["rankings"], [])

    def test_candidate_order_and_text_are_part_of_recording_identity(self):
        changed_text = deepcopy(ranking.PLAYBOOKS)
        changed_text[0]["text"] += " Clarification."
        for candidates in (list(reversed(ranking.PLAYBOOKS)), changed_text):
            with mock.patch.object(ranking, "PLAYBOOKS", candidates):
                self.assertEqual(ranking.rank(self.reports["checkout"])["mode"], "unavailable")

    def test_a_different_model_cannot_replay_the_capture(self):
        with mock.patch.object(ranking, "MODEL", "another-reranker"):
            self.assertEqual(ranking.rank(self.reports["checkout"])["mode"], "unavailable")

    def test_live_failure_fails_closed_even_for_a_recorded_query(self):
        with mock.patch.dict(os.environ, {ranking.SIE_ENV: "http://127.0.0.1:8080"}):
            with mock.patch.object(ranking, "request_json", side_effect=TimeoutError):
                self.assertEqual(ranking.rank(self.reports["checkout"])["mode"], "unavailable")

    def test_live_scores_from_nonlocal_or_malformed_responses_are_rejected(self):
        report = self.reports["checkout"]
        request = ranking.rerank_request(report)
        entry = ranking._recording()[ranking.request_key(request, ranking.candidate_ids())]
        duplicate_index = deepcopy(entry["response"])
        duplicate_index["results"][1]["index"] = duplicate_index["results"][0]["index"]
        nonfinite_score = deepcopy(entry["response"])
        nonfinite_score["results"][0]["relevance_score"] = float("nan")
        with mock.patch.dict(os.environ, {ranking.SIE_ENV: "http://127.0.0.1:8080"}):
            for response, route in ((entry["response"], "remote"), (duplicate_index, "local"), (nonfinite_score, "local")):
                with mock.patch.object(ranking, "request_json", return_value=(response, {"x-sie-served-by": route})):
                    self.assertEqual(ranking.rank(report)["mode"], "unavailable")

    def test_nonlocal_sie_address_is_unavailable(self):
        with mock.patch.dict(os.environ, {ranking.SIE_ENV: "http://example.invalid:8080"}):
            self.assertEqual(ranking.engine_info()["mode"], "unavailable")
            self.assertEqual(ranking.rank(self.reports["checkout"])["mode"], "unavailable")
