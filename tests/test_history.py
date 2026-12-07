import json
import os
from unittest import TestCase, mock

from landmark import history, sie


class HistoryTests(TestCase):
    @classmethod
    def setUpClass(cls):
        catalog = json.loads((history.ROOT / "cases" / "catalog.json").read_text(encoding="utf-8"))
        cls.reports = {case["id"]: case["report"] for case in catalog}

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {sie.LOCAL_ENV: "", sie.KEY_ENV: ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_index_matches_the_corpus_snapshot(self):
        documents, vectors, index = history.load_index()
        self.assertGreaterEqual(len(documents), 250)
        self.assertEqual(len(vectors), len(documents))
        self.assertEqual(index["model"], history.EMBED_MODEL)

    def test_recorded_catalog_reports_find_the_upstream_fixes(self):
        expected = {"checkout": 40619, "pagination": 41154, "navigation": 28305}
        for case_id, pr in expected.items():
            with self.subTest(case_id=case_id):
                found = history.find(self.reports[case_id])
                self.assertEqual(found["mode"], "recorded")
                self.assertEqual(found["results"][0]["pr"], pr)
                self.assertEqual(len(found["results"]), history.RESULTS)

    def test_unrecorded_or_edited_reports_have_no_offline_precedents(self):
        for report in ("", "An unseen report", self.reports["checkout"] + " again"):
            with self.subTest(report=report):
                self.assertEqual(history.find(report)["results"], [])

    def test_a_changed_corpus_invalidates_the_index(self):
        documents = history.corpus()
        documents[0] = {**documents[0], "title": documents[0]["title"] + " (edited)"}
        with mock.patch.object(history, "corpus", return_value=documents):
            self.assertEqual(history.find(self.reports["checkout"])["mode"], "unavailable")

    def test_live_failure_fails_closed(self):
        with mock.patch.dict(os.environ, {sie.LOCAL_ENV: "http://127.0.0.1:8080"}):
            with mock.patch.object(sie, "encode", side_effect=sie.SIEError("down")):
                self.assertEqual(history.find(self.reports["checkout"])["mode"], "unavailable")

    def test_self_hosted_search_ranks_by_cosine_similarity(self):
        documents, vectors, _ = history.load_index()
        with mock.patch.dict(os.environ, {sie.LOCAL_ENV: "http://127.0.0.1:8080"}):
            with mock.patch.object(sie, "encode", return_value=([list(vectors[5])], {})) as encode:
                with mock.patch.object(sie, "score") as score:
                    found = history.find("Any new report")
        self.assertEqual(found["mode"], "live")
        self.assertEqual(encode.call_args.args[0], history.EMBED_MODEL)
        score.assert_not_called()
        self.assertEqual(found["results"][0]["pr"], documents[5]["pr"])

    def test_serverless_search_reranks_the_shortlist(self):
        documents, vectors, _ = history.load_index(history.SERVERLESS_EMBED_MODEL)
        candidates, _ = history.shortlist(list(vectors[7]), vectors)
        scores = [float(index == len(candidates) - 1) for index in range(len(candidates))]
        with mock.patch.dict(os.environ, {sie.KEY_ENV: "key"}):
            with mock.patch.object(sie, "encode", return_value=([list(vectors[7])], {})) as encode:
                with mock.patch.object(sie, "score", return_value=(scores, {})) as score:
                    found = history.find("Any new report")
        self.assertEqual(found["mode"], "serverless")
        self.assertEqual(encode.call_args.args[0], history.SERVERLESS_EMBED_MODEL)
        self.assertEqual(score.call_args.args[0], history.SERVERLESS_RERANK_MODEL)
        self.assertEqual(found["results"][0]["pr"], documents[candidates[-1]]["pr"])
        self.assertEqual(found["rerankModel"], history.SERVERLESS_RERANK_MODEL)
