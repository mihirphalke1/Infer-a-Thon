import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
from threading import Thread
from time import monotonic
import unittest
from unittest.mock import patch

from landmark import netguard, sandbox
from landmark.snapshot import snapshot


class AddressTests(unittest.TestCase):
    def test_ordinary_addresses_are_tidied(self):
        for typed, expected in [("amazon.com", "https://amazon.com/"), ("HTTP://Example.com/a?b=1#c", "http://example.com/a?b=1"),
                                ("https://bücher.example", "https://xn--bcher-kva.example/")]:
            self.assertEqual(sandbox.clean_address(typed), expected)

    def test_everything_that_is_not_a_public_website_is_refused(self):
        for address in ("", "localhost", "http://127.0.0.1", "http://[::1]/", "http://2130706433", "http://0x7f.1", "127.1",
                        "file:///etc/passwd", "javascript:alert(1)", "data:text/html,x", "ftp://example.com", "printer.local",
                        "https://db.internal", "https://example.com:22", "https://user:pw@example.com", "http://intranet",
                        "https://exa mple.com", "https://example.com\\@127.0.0.1", "chrome://settings", "x" * 3000):
            with self.subTest(address=address[:40]), self.assertRaises(sandbox.FetchError):
                sandbox.clean_address(address)

    def test_private_and_disguised_addresses_are_not_public(self):
        for address in ("10.0.0.1", "192.168.1.1", "172.16.0.1", "127.0.0.1", "169.254.169.254", "0.0.0.0", "100.64.0.1",
                        "224.0.0.1", "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::"):
            with self.subTest(address=address):
                self.assertFalse(netguard.is_public(address))
        self.assertTrue(netguard.is_public("93.184.215.14"))
        self.assertTrue(netguard.is_public("2606:2800:220:1:248:1893:25c8:1946"))

    def test_one_private_answer_refuses_the_whole_name(self):
        answers = [(0, 0, 0, "", ("93.184.215.14", 443)), (0, 0, 0, "", ("10.0.0.5", 443))]
        with patch("socket.getaddrinfo", return_value=answers), self.assertRaises(netguard.Refused):
            netguard.resolve("mixed.example", 443)


class GuardTests(unittest.TestCase):
    def ask(self, guard, line):
        with socket.create_connection(("127.0.0.1", guard.server_address[1]), timeout=5) as connection:
            connection.sendall(line.encode() + b"\r\n\r\n")
            return connection.recv(200)

    def test_the_proxy_refuses_private_hosts_odd_ports_and_writes(self):
        with netguard.Guard() as guard:
            for line in ("CONNECT 127.0.0.1:443 HTTP/1.1", "CONNECT localhost:80 HTTP/1.1", "CONNECT 169.254.169.254:80 HTTP/1.1",
                         "GET http://127.0.0.1/ HTTP/1.1", "CONNECT 93.184.215.14:22 HTTP/1.1", "POST http://example.com/ HTTP/1.1"):
                with self.subTest(line=line):
                    self.assertIn(b"403", self.ask(guard, line))


class EnvironmentTests(unittest.TestCase):
    def test_the_worker_never_sees_secrets(self):
        with patch.dict(os.environ, {"SIE_API_KEY": "secret", "AWS_SECRET_ACCESS_KEY": "secret"}):
            environment = sandbox._environment("/tmp/x")
        self.assertNotIn("secret", environment.values())
        self.assertEqual(environment["HOME"], "/tmp/x")


class SnapshotTests(unittest.TestCase):
    def test_code_is_removed_and_the_rest_is_kept(self):
        copy = snapshot('<!doctype html><html lang="en"><head><base href="/x/"><script>bad()</script><meta http-equiv="refresh" content="0">'
                        '<link rel="stylesheet" href="a.css"></head><body onload="bad()"><iframe src="https://e.example"></iframe>'
                        '<a href="java\nscript:bad()">Go</a><p>Kept &amp; safe</p></body></html>', "https://e.example/", None,
                        {"https://e.example/x/a.css": "p { color: red }"}.get)
        for word in ("bad()", "iframe", "http-equiv", "<base", "onload", "script:"):
            self.assertNotIn(word, copy)
        self.assertIn("<p>Kept &amp; safe</p>", copy)
        self.assertIn("<style>p { color: red }</style>", copy)


PAGES = {
    "/ok": '<!doctype html><html lang="en"><head><title>Shop</title><link rel="stylesheet" href="/s.css"></head><body><h1>Shop</h1>'
           '<p id="p">Hello there</p><script>document.getElementById("p").textContent = "Drawn by script";'
           'fetch("/write", {method: "POST", body: "x"}).catch(() => 0);'
           'fetch("http://127.0.0.1:PRIVATE/secret").then(() => document.title = "LEAKED").catch(() => 0);</script></body></html>',
    "/robot": "<!doctype html><title>Just a moment...</title><p>Checking your browser</p>",
    "/challenge": "<!doctype html><title>Client Challenge</title><p>Loading</p>",
    "/loop": "<!doctype html><title>Loop</title><p>Hi</p><script>setTimeout(() => { for (;;) {} }, 50)</script>",
    "/away": "",
}


@unittest.skipUnless(os.getenv("LANDMARK_TEST_CHROMIUM") == "1", "set LANDMARK_TEST_CHROMIUM=1 for real Chromium checks")
class LiveSandboxTests(unittest.TestCase):
    def setUp(self):
        self.seen, self.private_seen = [], []
        self.private = self.serve(self.private_seen)
        self.site = self.serve(self.seen)
        self.host = f"127.0.0.1:{self.site}"

    def serve(self, seen):
        test = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(("GET", self.path))
                if self.path == "/away":
                    self.send_response(302)
                    self.send_header("Location", f"http://127.0.0.1:{test.private}/secret")
                    self.end_headers()
                    return
                body = ("p { color: rgb(1, 2, 3) }" if self.path == "/s.css"
                        else PAGES.get(self.path, "").replace("PRIVATE", str(test.private))).encode()
                self.send_response(200 if body else 404)
                self.send_header("Content-Type", "text/css" if self.path == "/s.css" else "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                seen.append(("POST", self.path))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def fetch(self, path, **options):
        return sandbox.fetch(f"http://{self.host}{path}", test_hosts=(self.host,), **options)

    def test_a_script_drawn_page_comes_back_inert_and_nothing_leaks(self):
        page = self.fetch("/ok")
        self.assertIn("Drawn by script", page["html"])
        self.assertIn("rgb(1, 2, 3)", page["html"])
        self.assertNotIn("<script", page["html"])
        self.assertEqual(page["title"], "Shop")
        self.assertNotIn("POST", {method for method, _ in self.seen})
        self.assertEqual(self.private_seen, [])

    def test_redirects_to_a_private_address_are_stopped(self):
        with self.assertRaises(sandbox.FetchError):
            self.fetch("/away")
        self.assertEqual(self.private_seen, [])

    def test_robot_checks_and_missing_pages_get_a_plain_message(self):
        with self.assertRaisesRegex(sandbox.FetchError, "robots"):
            self.fetch("/robot")
        with self.assertRaisesRegex(sandbox.FetchError, "robots"):
            self.fetch("/challenge")
        with self.assertRaisesRegex(sandbox.FetchError, "no page"):
            self.fetch("/missing")

    def test_a_page_that_never_stops_is_stopped(self):
        started = monotonic()
        with self.assertRaises(sandbox.FetchError):
            self.fetch("/loop", seconds=20)
        self.assertLess(monotonic() - started, 40)


if __name__ == "__main__":
    unittest.main()
