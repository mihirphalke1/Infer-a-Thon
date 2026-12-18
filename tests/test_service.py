"""The hosted service, its queue and keys, and the GitHub App receiver. SQLite only; no network."""

from contextlib import contextmanager
import hashlib
import hmac
import json
import tempfile
import threading
import unittest
from unittest import mock
from urllib import request
from urllib.error import HTTPError

from landmark import github_app, service


def database(folder):
    return service.Database(f"sqlite:///{folder}/service.sqlite3")


@contextmanager
def running(db):
    server = service.Server(("127.0.0.1", 0), service.Handler)
    server.db = db
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def call(url, method="GET", body=None, headers=None):
    data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
    sent = request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with request.urlopen(sent, timeout=10) as response:
            return response.status, response.read()
    except HTTPError as exc:
        return exc.code, exc.read()


def signed(secret, body):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


DEPLOYED = {
    "deployment_status": {"state": "success", "environment_url": "https://preview.example.com/"},
    "deployment": {"sha": "a" * 40, "environment": "Preview"},
    "repository": {"full_name": "team/site"},
    "installation": {"id": 42},
}


class QueueTests(unittest.TestCase):
    def test_jobs_are_claimed_oldest_first_and_only_once(self):
        with tempfile.TemporaryDirectory() as folder:
            db = database(folder)
            first = service.enqueue(db, "url", {"url": "https://example.com/"})
            second = service.enqueue(db, "url", {"url": "https://example.org/"})
            self.assertEqual(service.claim(db, "one")[0], first)
            self.assertEqual(service.claim(db, "two")[0], second)
            self.assertIsNone(service.claim(db, "three"))

    def test_the_score_falls_as_problems_get_worse(self):
        self.assertEqual(service.score([]), 100)
        light = service.score([{"kind": "title"}] * 3)
        heavy = service.score([{"kind": "button"}] * 3)
        self.assertGreater(light, heavy)
        self.assertGreater(heavy, 0)

    def test_the_badge_names_its_score(self):
        self.assertIn("74/100", service.badge(74))
        self.assertIn("not checked", service.badge(None))


class ApiTests(unittest.TestCase):
    def test_keys_limits_and_private_addresses(self):
        with tempfile.TemporaryDirectory() as folder:
            db = database(folder)
            key = service.create_key(db, "test", hourly=2)
            with running(db) as address:
                status, _ = call(address + "/v1/checks", "POST", {"url": "https://example.com/"})
                self.assertEqual(status, 401)
                auth = {"Authorization": f"Bearer {key}"}
                status, body = call(address + "/v1/checks", "POST", {"url": "http://127.0.0.1/admin"}, auth)
                self.assertEqual(status, 400, body)
                status, body = call(address + "/v1/checks", "POST", {"url": "https://example.com/"}, auth)
                self.assertEqual(status, 202, body)
                job = json.loads(body)["id"]
                status, body = call(address + f"/v1/checks/{job}", headers=auth)
                self.assertEqual((status, json.loads(body)["status"]), (200, "queued"))
                status, _ = call(address + "/v1/checks", "POST", {"url": "https://example.org/"}, auth)
                self.assertEqual(status, 429)
                # Reading results never counts against the limit.
                self.assertEqual(call(address + f"/v1/checks/{job}", headers=auth)[0], 200)
                # Checks made with a key are never readable without it.
                self.assertEqual(call(address + f"/v1/reports/{job}")[0], 404)


class HistoryTests(unittest.TestCase):
    def finish(self, db, kind, payload, key_hash):
        """Run one job through process() with a stand-in workflow, so only the storage is under test."""
        job = service.enqueue(db, kind, payload, key_hash=key_hash)
        workflow = mock.Mock()
        workflow._scan.return_value = {"id": "run", "findings": []}
        workflow.report.return_value = "report"
        fetched = {"url": payload["url"], "html": "<p>x</p>", "title": "x"}
        with mock.patch("landmark.sandbox.fetch", return_value=fetched), \
                mock.patch("landmark.snapshot.snapshot", return_value="<p>x</p>"), \
                mock.patch.object(service, "_tell_github"):
            service.process(db, workflow, job, kind, payload)

    def test_history_belongs_to_its_key_and_captures_stay_private(self):
        with tempfile.TemporaryDirectory() as folder:
            db = database(folder)
            mine, theirs = service.create_key(db, "mine"), service.create_key(db, "theirs")
            self.finish(db, "capture", {"url": "https://shop.example.com/account?token=secret#orders", "html": "<p>x</p>"},
                        service._hash(mine))
            with running(db) as address:
                status, body = call(address + "/v1/sites/shop.example.com", headers={"Authorization": f"Bearer {mine}"})
                self.assertEqual(status, 200, body)
                pages = [item["page"] for item in json.loads(body)["history"]]
                self.assertEqual(pages, ["https://shop.example.com/account"])
                status, body = call(address + "/v1/sites/shop.example.com", headers={"Authorization": f"Bearer {theirs}"})
                self.assertEqual(json.loads(body)["history"], [])
                # A capture from someone's own browser never feeds the public badge.
                self.assertIn(b"not checked", call(address + "/v1/badge/shop.example.com.svg")[1])
            self.finish(db, "url", {"url": "https://shop.example.com/"}, service._hash(theirs))
            with running(db) as address:
                self.assertIn(b"100/100", call(address + "/v1/badge/shop.example.com.svg")[1])


class GitHubAppTests(unittest.TestCase):
    secret = "webhook-secret"

    def deliver(self, db, payload, event="deployment_status", secret=None):
        body = json.dumps(payload).encode()
        headers = {"X-GitHub-Event": event, "X-Hub-Signature-256": signed(secret or self.secret, body)}
        return github_app.receive(db, headers, body, environment={"GITHUB_WEBHOOK_SECRET": self.secret})

    def test_only_signed_deliveries_are_accepted(self):
        with tempfile.TemporaryDirectory() as folder:
            db = database(folder)
            self.assertEqual(self.deliver(db, DEPLOYED, secret="wrong")[0], 401)
            status, _ = github_app.receive(db, {}, b"{}", environment={})
            self.assertEqual(status, 503)
            self.assertEqual(self.deliver(db, {"zen": "hi"}, event="ping")[0], 200)

    def test_a_finished_preview_is_queued_and_marked_pending(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(github_app, "set_status") as status:
            db = database(folder)
            code, body = self.deliver(db, DEPLOYED)
            self.assertEqual(code, 202)
            job, kind, payload = service.claim(db, "worker")
            self.assertEqual((job, kind), (body["job"], "url"))
            self.assertEqual(payload["url"], "https://preview.example.com/")
            self.assertEqual(payload["github"], {"repo": "team/site", "sha": "a" * 40, "installation": 42,
                                                 "environment": "Preview"})
            self.assertEqual(status.call_args[0][1], "pending")

    def test_unfinished_or_private_deployments_are_ignored(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(github_app, "set_status"):
            db = database(folder)
            pending = json.loads(json.dumps(DEPLOYED))
            pending["deployment_status"]["state"] = "in_progress"
            private = json.loads(json.dumps(DEPLOYED))
            private["deployment_status"]["environment_url"] = "http://10.0.0.5/"
            for payload in (pending, private):
                code, body = self.deliver(db, payload)
                self.assertEqual(code, 202)
                self.assertIn("ignored", body)
            self.assertIsNone(service.claim(db, "worker"))

    def test_the_commit_status_reports_blocking_problems(self):
        state, text = github_app.outcome({"score": 61, "findings": [{"kind": "button"}, {"kind": "title"}]})
        self.assertEqual(state, "failure")
        self.assertIn("1 blocking, 2 in all", text)
        self.assertEqual(github_app.outcome({"score": 100, "findings": []}), ("success", "No problems found"))

    def test_the_status_links_to_the_public_report(self):
        calls = []
        with mock.patch.object(github_app, "installation_token", return_value="token"), \
                mock.patch.object(github_app, "_call", side_effect=lambda *args, **kwargs: calls.append(args)):
            github_app.report("b" * 32, {"score": 90, "findings": [{"kind": "title"}]},
                              {"repo": "team/site", "sha": "c" * 40, "installation": 7},
                              environment={"LANDMARK_PUBLIC_URL": "https://landmark.example/"})
        method, path, token, body = calls[0]
        self.assertEqual((method, path, token), ("POST", f"/repos/team/site/statuses/{'c' * 40}", "token"))
        self.assertEqual(body["state"], "success")
        self.assertEqual(body["target_url"], f"https://landmark.example/v1/reports/{'b' * 32}")

    def test_the_app_token_is_signed_with_the_app_key(self):
        try:
            import jwt
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
        except ImportError:
            self.skipTest("PyJWT[crypto] is in the service extra")
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
        token = github_app.app_token({"GITHUB_APP_ID": "123", "GITHUB_APP_PRIVATE_KEY": pem}, now=1_700_000_000)
        claims = jwt.decode(token, key.public_key(), algorithms=["RS256"], options={"verify_exp": False, "verify_iat": False})
        self.assertEqual(claims["iss"], "123")
        self.assertEqual(claims["exp"] - claims["iat"], 600)

    def test_github_being_down_never_fails_a_check(self):
        with mock.patch.object(github_app, "report", side_effect=github_app.GitHubError("down")), \
                self.assertLogs(level="ERROR"):
            service._tell_github("d" * 32, {"github": {"repo": "a/b", "sha": "e", "installation": 1}}, {"findings": []}, None)
        service._tell_github("d" * 32, {}, {"findings": []}, None)  # not from the App: nothing to do


if __name__ == "__main__":
    unittest.main()
