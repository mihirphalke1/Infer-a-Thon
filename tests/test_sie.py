import json
import os
from unittest import TestCase, mock

from landmark import ranking, sie


class FakeResponse:
    def __init__(self, body, status=200, headers=()):
        self.status = status
        self._body = json.dumps(body).encode()
        self._headers = list(headers)

    def read(self, limit=None):
        return self._body

    def getheaders(self):
        return self._headers


class FakeConnection:
    instances = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.sent = host, port, None
        FakeConnection.instances.append(self)

    def request(self, method, path, body=None, headers=None):
        self.sent = {"method": method, "path": path, "body": json.loads(body) if body else None,
                     "headers": headers or {}}

    def getresponse(self):
        return FakeResponse(self.reply)

    def close(self):
        pass


class TransportTests(TestCase):
    def setUp(self):
        FakeConnection.instances = []
        patcher = mock.patch.dict(os.environ, {sie.LOCAL_ENV: "", sie.KEY_ENV: ""})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_no_configuration_means_no_live_target(self):
        self.assertIsNone(sie.target())

    def test_local_url_wins_and_must_be_loopback(self):
        with mock.patch.dict(os.environ, {sie.LOCAL_ENV: "http://127.0.0.1:8080", sie.KEY_ENV: "secret"}):
            self.assertEqual(sie.target()["kind"], "local")
        with mock.patch.dict(os.environ, {sie.LOCAL_ENV: "http://example.com:8080"}):
            with self.assertRaises(ValueError):
                sie.target()

    def test_api_key_goes_only_to_the_serverless_origin_as_a_bearer_token(self):
        reply = {"model": "m", "scores": [{"item_id": "c1", "score": 2.0}, {"item_id": "c0", "score": 1.0}]}
        FakeConnection.reply = reply
        with mock.patch.dict(os.environ, {sie.KEY_ENV: "secret-key"}):
            with mock.patch("http.client.HTTPSConnection", FakeConnection):
                scores, _ = sie.score("m", "q", ["a", "b"])
        self.assertEqual(scores, [1.0, 2.0])
        connection = FakeConnection.instances[0]
        self.assertEqual((connection.host, connection.port), ("api.superlinked.com", 443))
        self.assertEqual(connection.sent["headers"]["Authorization"], "Bearer secret-key")
        self.assertEqual(connection.sent["path"], "/v1/score/m")

    def test_local_requests_carry_no_credentials(self):
        FakeConnection.reply = {"model": "m", "items": [{"dense": {"values": [0.5, 0.5]}}]}
        with mock.patch.dict(os.environ, {sie.LOCAL_ENV: "http://127.0.0.1:8080", sie.KEY_ENV: "secret-key"}):
            with mock.patch("http.client.HTTPConnection", FakeConnection):
                vectors, _ = sie.encode("m", ["x"], is_query=True)
        self.assertEqual(vectors, [[0.5, 0.5]])
        sent = FakeConnection.instances[0].sent
        self.assertNotIn("Authorization", sent["headers"])
        self.assertTrue(sent["body"]["params"]["options"]["is_query"])

    def test_malformed_scores_are_rejected(self):
        for scores in ([{"item_id": "c0", "score": float("inf")}],
                       [{"item_id": "c0", "score": 1}, {"item_id": "c0", "score": 2}],
                       [{"item_id": "c9", "score": 1}]):
            with self.subTest(scores=scores), mock.patch.object(sie, "call", return_value=({"model": "m", "scores": scores}, {})):
                with self.assertRaises(sie.SIEError):
                    sie.score("m", "q", ["a", "b"] if len(scores) == 2 else ["a"])

    def test_serverless_playbook_ranking_uses_native_scores(self):
        scores = [0.1, 3.0, 0.2, 0.3]
        with mock.patch.dict(os.environ, {sie.KEY_ENV: "secret-key"}):
            with mock.patch.object(sie, "score", return_value=(scores, {})):
                result = ranking.rank("The page title is not a heading.")
        self.assertEqual(result["mode"], "serverless")
        self.assertEqual(result["model"], ranking.SERVERLESS_MODEL)
        self.assertEqual(result["rankings"][0]["id"], ranking.PLAYBOOKS[1]["id"])

    def test_serverless_readiness_uses_the_model_listing(self):
        listing = {"data": [{"id": ranking.SERVERLESS_MODEL}]}
        with mock.patch.dict(os.environ, {sie.KEY_ENV: "secret-key"}):
            with mock.patch.object(sie, "call", return_value=(listing, {})) as call:
                self.assertTrue(sie.ready(ranking.SERVERLESS_MODEL))
                self.assertFalse(sie.ready("cross-encoder/ms-marco-MiniLM-L-6-v2"))
        self.assertEqual(call.call_args.args[0], "/v1/models")

    def test_serverless_failure_fails_closed(self):
        with mock.patch.dict(os.environ, {sie.KEY_ENV: "secret-key"}):
            with mock.patch.object(sie, "score", side_effect=sie.SIEError("HTTP 401")):
                self.assertEqual(ranking.rank("Any report")["mode"], "unavailable")
