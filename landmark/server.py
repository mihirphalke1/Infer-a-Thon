"""Serve the local Landmark workspace and its same-origin JSON API."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import mimetypes
import os
from pathlib import Path, PurePosixPath
import re
from urllib.parse import parse_qs, unquote, urlsplit

from . import paths
from . import realsites
from .benchmark import Live
from .library import Library
from .storage import RunStore
from .workflow import Workflow, WorkflowError, for_display, load_cases


WEB_ROOT = paths.ROOT / "web"
BODY_LIMIT = 16 * 1024
SUGGESTION_LIMIT = 256 * 1024
IMPORT_LIMIT = 128 * 1024
PAGE_LIMIT = 12 * 1024 * 1024  # a 5 MB page, escaped as JSON
EXTENSION_ORIGIN = re.compile(r"(chrome|moz)-extension://[a-z0-9-]{1,64}")
CAPTURE_LIMIT = 24 * 1024 * 1024  # the page, its styles and up to eight pictures
RUN_ROUTE = re.compile(r"/api/runs/([^/]+)(?:/(approve|suggestions|proof|source|pr|report|acr|listen|listen-after|words|words-after|view|view-after))?\Z")
ASSETS = {".html", ".css", ".js", ".mjs", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".ico", ".woff", ".woff2"}
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; object-src 'none'; frame-src 'self'; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'"
)
# The checked page, shown inside the See it view: sandboxed, so nothing in it runs or reaches Landmark.
# How See it shows the page to people with colour blindness (Machado, Oliveira and Fernandes, 2009,
# full strength, in linear RGB) or blurry vision. Chrome doesn't apply an SVG filter to a frame from
# outside, so the filter goes inside the copy itself.
SEE_FILTERS = {
    "protanopia": "0.152286 1.052583 -0.204868 0 0  0.114503 0.786281 0.099216 0 0  -0.003882 -0.048116 1.051998 0 0  0 0 0 1 0",
    "deuteranopia": "0.367322 0.860646 -0.227968 0 0  0.280085 0.672501 0.047413 0 0  -0.011820 0.042940 0.968881 0 0  0 0 0 1 0",
    "tritanopia": "1.255528 -0.076749 -0.178779 0 0  -0.078411 0.930809 0.147602 0 0  0.004733 0.691367 0.303900 0 0  0 0 0 1 0",
}


def see_through(html, mode):
    """The page copy as someone with this kind of sight sees it. Unknown modes leave it as designed."""
    if mode in SEE_FILTERS:
        look = ('<svg aria-hidden="true" focusable="false" style="position:absolute!important;width:0!important;'
                'height:0!important;overflow:hidden!important"><filter id="landmark-see-filter" '
                'color-interpolation-filters="linearRGB"><feColorMatrix type="matrix" '
                f'values="{SEE_FILTERS[mode]}"/></filter></svg>'
                '<style>html{filter:url(#landmark-see-filter)!important}</style>')
    elif mode == "blur":
        look = "<style>html{filter:blur(2.5px)!important}</style>"
    else:
        return html
    closing = html.lower().rfind("</body>")
    return html[:closing] + look + html[closing:] if closing >= 0 else html + look


VIEW_CSP = (
    "sandbox; default-src 'none'; style-src 'unsafe-inline' data: https:; img-src data: https:; "
    "font-src data: https:; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
)


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    # The page loads about 16 files at once. The default queue of 5 refused some of them ("connection reset"),
    # which left the page blank after a hard reload.
    request_queue_size = 128

    def __init__(self, port, workflow):
        self.workflow = workflow
        self.benchmark = Live()
        super().__init__(("127.0.0.1", port), Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "Landmark"
    sys_version = ""

    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("HEAD")

    def do_POST(self):
        self._dispatch("POST")

    def log_message(self, format_string, *arguments):
        if len(arguments) >= 2:
            logging.info("Landmark HTTP %s", arguments[1])

    def _dispatch(self, method):
        try:
            port = self.server.server_address[1]
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            if port == 80:
                hosts.update({"127.0.0.1", "localhost"})
            host = self.headers.get("Host", "").lower()
            if len(self.headers.get_all("Host", [])) != 1 or host not in hosts:
                raise WorkflowError(403, "Use the local Landmark server address.")
            target = urlsplit(self.path)
            if target.scheme or target.netloc or target.fragment:
                raise WorkflowError(400, "Invalid request target.")
            if method == "POST":
                self._post(target.path, host)
            else:
                self._get(target.path, parse_qs(target.query))
        except WorkflowError as exc:
            self._json(exc.status, {"error": str(exc), **({"ownBrowser": True} if exc.own_browser else {})})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception:
            logging.exception("Local request failed")
            self._json(500, {"error": "The local workspace could not complete the request."})

    def _get(self, path, query=None):
        workflow = self.server.workflow
        if path == "/api/workspace":
            self._json(200, workflow.workspace())
            return
        if path == "/api/benchmark":
            self._json(200, self.server.benchmark.status())
            return
        if path == "/api/realsites":
            saved = realsites.load()
            self._json(200 if saved else 404, saved or {"error": "No website results are saved yet. Run python -m landmark.realsites."})
            return
        if match := RUN_ROUTE.fullmatch(path):
            run_id, action = match.groups()
            if action in ("approve", "suggestions"):
                raise WorkflowError(405, "Use POST to change a run.")
            if action == "source":
                source = workflow.get_source(run_id)
                self._respond(200, source.encode("utf-8"), "application/octet-stream",
                              filename=f"landmark-{run_id}.html")
                return
            if action == "report":
                markdown = workflow.report(run_id)
                self._respond(200, markdown.encode("utf-8"), "text/markdown; charset=utf-8",
                              filename=f"landmark-{run_id}-report.md")
                return
            if action == "acr":
                html = workflow.conformance(run_id)
                self._respond(200, html.encode("utf-8"), "text/html; charset=utf-8",
                              filename=f"landmark-{run_id}-conformance-draft.html")
                return
            if action in ("listen", "listen-after", "words", "words-after"):
                text, audio = workflow.listen(run_id, "after" if action.endswith("after") else "before",
                                              speak=action.startswith("listen"))
                if action.startswith("words"):
                    self._json(200, {"text": text, "spoken": audio is not None})
                elif audio is None:
                    raise WorkflowError(503, "Speech needs SIE. Your browser's own voice can read the words instead.")
                else:
                    self._respond(200, audio, "audio/wav")
                return
            if action in ("view", "view-after"):
                html = see_through(workflow.view(run_id, after=action == "view-after"), (query or {}).get("see", [""])[0])
                self._respond(200, html.encode("utf-8"), "text/html; charset=utf-8", csp=VIEW_CSP, framing="SAMEORIGIN")
                return
            if action == "pr":
                markdown = workflow.pull_request(run_id)
                self._respond(200, markdown.encode("utf-8"), "text/markdown; charset=utf-8",
                              filename=f"landmark-{run_id}-pull-request.md")
                return
            filename = f"landmark-{run_id}-proof.json" if action == "proof" else None
            self._json(200, workflow.get_run(run_id), filename=filename)
            return
        if path == "/api" or path.startswith("/api/"):
            raise WorkflowError(404, "API route not found.")
        self._static(path)

    def _post(self, path, host):
        origin = self.headers.get("Origin")
        # Landmark Lens sends the tab the person chose to check. A web page can't claim an extension's
        # origin, so only an installed extension gets in, and only to hand over a page for a report.
        from_lens = (path == "/api/captures" and origin is not None
                     and EXTENSION_ORIGIN.fullmatch(origin) is not None
                     and self.headers.get("Sec-Fetch-Site") in {None, "none", "cross-site"})
        if not from_lens and (len(self.headers.get_all("Origin", [])) != 1 or origin != f"http://{host}"
                              or self.headers.get("Sec-Fetch-Site") not in {None, "same-origin"}):
            raise WorkflowError(403, "Open Landmark at its local address to make changes.")
        workflow = self.server.workflow
        if path == "/api/cases":
            body = self._body(IMPORT_LIMIT)
            try:
                case = workflow.library.add(body)
            except ValueError as exc:
                raise WorkflowError(400, str(exc)) from exc
            self._json(201, case)
            return
        if path == "/api/pages":
            case, run = workflow.check_page(self._body(PAGE_LIMIT))
            self._json(201, {"case": for_display(case), "run": run})
            return
        if path == "/api/sites":
            body = self._body(BODY_LIMIT)
            if set(body) != {"url"}:
                raise WorkflowError(400, "Provide a web address.")
            case, run = workflow.check_url(body["url"])
            self._json(201, {"case": for_display(case), "run": run})
            return
        if path == "/api/captures":
            # A page the person opened in their own browser, sent from the Check with Landmark bookmark.
            case, run = workflow.check_capture(self._body(CAPTURE_LIMIT))
            self._json(201, {"case": for_display(case), "run": run})
            return
        if path == "/api/benchmark":
            if self._body(BODY_LIMIT):
                raise WorkflowError(400, "The benchmark takes no options.")
            self._json(202, self.server.benchmark.start())
            return
        if path == "/api/scans":
            body = self._body(BODY_LIMIT)
            if set(body) != {"caseId"}:
                raise WorkflowError(400, "Provide a case ID.")
            self._json(201, workflow.scan_page(body["caseId"]))
            return
        if path == "/api/runs":
            body = self._body(BODY_LIMIT)
            if ("caseId" not in body or set(body) - {"caseId", "report"}
                    or ("report" in body and not isinstance(body["report"], str))):
                raise WorkflowError(400, "Provide a case ID and, optionally, a report.")
            self._json(201, workflow.analyze(body["caseId"], body.get("report")))
            return
        if (match := RUN_ROUTE.fullmatch(path)) and match[2] == "suggestions":
            body = self._body(SUGGESTION_LIMIT)
            if "choices" not in body or not set(body) <= {"choices", "skip"}:
                raise WorkflowError(400, "Provide the accepted suggestions, and the fixes to leave out.")
            self._json(201, workflow.apply_suggestions(match[1], body["choices"], body.get("skip")))
            return
        if (match := RUN_ROUTE.fullmatch(path)) and match[2] == "approve":
            body = self._body(BODY_LIMIT)
            if set(body) != {"digest"}:
                raise WorkflowError(400, "Provide the review digest only.")
            self._json(200, workflow.approve(match[1], body["digest"]))
            return
        raise WorkflowError(404, "API route not found.")

    def _body(self, limit):
        if (len(self.headers.get_all("Content-Type", [])) != 1
                or self.headers.get_content_type() != "application/json"):
            raise WorkflowError(415, "Send an application/json request.")
        if self.headers.get("Transfer-Encoding") is not None:
            raise WorkflowError(400, "Send a JSON body with a content length.")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,8}", lengths[0]):
            raise WorkflowError(400, "Send a JSON body with a content length.")
        length = int(lengths[0])
        if length > limit:
            raise WorkflowError(413, "The JSON request exceeds its size limit.")
        content = self.rfile.read(length)
        try:
            if len(content) != length:
                raise ValueError("Incomplete body")
            body = json.loads(content.decode("utf-8"), object_pairs_hook=_unique_object)
        except (ValueError, RecursionError) as exc:
            raise WorkflowError(400, "Send a valid JSON object.") from exc
        if not isinstance(body, dict):
            raise WorkflowError(400, "Send a valid JSON object.")
        return body

    def _static(self, path):
        relative = PurePosixPath(unquote(path).lstrip("/") or "index.html")
        if (len(relative.parts) == 0 or any(part.startswith(".") for part in relative.parts)
                or relative.suffix not in ASSETS or "\x00" in str(relative)):
            raise WorkflowError(404, "Page not found.")
        root = WEB_ROOT.resolve()
        target = (root / relative).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise WorkflowError(404, "Page not found.")
        content_type = mimetypes.guess_type(target)[0] or "application/octet-stream"
        self._respond(200, target.read_bytes(), content_type)

    def _json(self, status, body, *, filename=None):
        self._respond(status, json.dumps(body, indent=2 if filename else None).encode("utf-8"),
                      "application/json; charset=utf-8", filename=filename)

    def _respond(self, status, body, content_type, *, filename=None, csp=CSP, framing="DENY"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", framing)
        self.send_header("Referrer-Policy", "no-referrer")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


def main():
    parser = argparse.ArgumentParser(description="Run the local Landmark workbench.")
    parser.add_argument("--port", type=int, default=4173)
    arguments = parser.parse_args()
    if not 0 <= arguments.port <= 65535:
        parser.error("--port must be between 0 and 65535")
    data_directory = paths.data_directory(os.environ)
    workflow = Workflow(RunStore(data_directory), load_cases(paths.ROOT / "cases"), library=Library(data_directory))
    with LocalServer(arguments.port, workflow) as server:
        print(f"Landmark is running at http://127.0.0.1:{server.server_address[1]}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
