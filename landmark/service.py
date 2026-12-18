"""Landmark as a hosted service: an HTTP API, a job queue and workers that scale out.

    landmark-service api        the API (Cloud Run service, or any container host)
    landmark-service worker     a worker; run as many as you need
    landmark-service keys create NAME [--hourly 200]
                                make an API key (printed once, stored only as a hash)

Storage is Postgres when DATABASE_URL is set (pip install "landmark-a11y[service]"), or a
SQLite file otherwise. The queue is a table: workers claim jobs with
``FOR UPDATE SKIP LOCKED``, so any number can run side by side and a job is never
done twice. A job whose worker died is handed out again after five minutes.

The API never opens websites itself. Workers do, one page at a time, through the same
sandbox as the local app (separate process, network guard, private addresses refused).

API (JSON, ``Authorization: Bearer <key>``):
    POST /v1/checks          {"url": ...} or {"html": ..., "filename": ...}  -> 202 {"id": ...}
    POST /v1/captures        {"url", "title", "html"} from the Landmark Lens extension
    GET  /v1/checks/ID       status, then the result
    GET  /v1/checks/ID/sarif | /report | /acr
    GET  /v1/sites/HOST      score history for a site, from this key's own checks
    GET  /v1/badge/HOST.svg  the latest score of a public check (not a Lens capture), for a README (no key needed)
    GET  /healthz
"""

import argparse
from contextlib import contextmanager
from hashlib import sha256
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import re
import secrets
import socket
import sqlite3
import tempfile
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4

from . import __version__, paths

BODY_LIMIT = 6 * 1024 * 1024
STALE = 300
SCHEMA = [
    """CREATE TABLE IF NOT EXISTS api_keys (hash TEXT PRIMARY KEY, name TEXT NOT NULL, hourly INTEGER NOT NULL,
       created DOUBLE PRECISION NOT NULL, revoked INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, key_hash TEXT, kind TEXT NOT NULL, payload TEXT NOT NULL,
       status TEXT NOT NULL, result TEXT, error TEXT, created DOUBLE PRECISION NOT NULL, started DOUBLE PRECISION,
       finished DOUBLE PRECISION, worker TEXT, attempts INTEGER NOT NULL DEFAULT 0)""",
    "CREATE INDEX IF NOT EXISTS jobs_queue ON jobs (status, created)",
    """CREATE TABLE IF NOT EXISTS usage (key_hash TEXT NOT NULL, hour BIGINT NOT NULL, count INTEGER NOT NULL,
       PRIMARY KEY (key_hash, hour))""",
    # History belongs to the key that asked. Only pages the service fetched itself are public (the badge);
    # Lens captures can come from signed-in pages, so they are never shown to anyone else.
    """CREATE TABLE IF NOT EXISTS site_history (site TEXT NOT NULL, page TEXT NOT NULL, checked DOUBLE PRECISION NOT NULL,
       problems INTEGER NOT NULL, score INTEGER NOT NULL, job TEXT NOT NULL, key_hash TEXT, public INTEGER NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS site_history_site ON site_history (site, key_hash, checked)",
]


class Database:
    """The few queries the service needs, written once for SQLite and Postgres ("?" placeholders)."""

    def __init__(self, url=None):
        self.url = url or os.environ.get("DATABASE_URL") or ""
        self.postgres = self.url.startswith(("postgres://", "postgresql://"))
        if self.postgres:
            import psycopg  # noqa: F401  (pip install "landmark-a11y[service]")
        else:
            self.path = self.url.removeprefix("sqlite:///") if self.url else str(
                paths.data_directory(os.environ) / "service.sqlite3")
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        with self.connection() as db:
            if self.postgres:
                # Containers start together; without a lock, two CREATE TABLE IF NOT EXISTS can still collide.
                db.execute("SELECT pg_advisory_xact_lock(7203391)")
            for statement in SCHEMA:
                db.execute(statement)

    @contextmanager
    def connection(self):
        if self.postgres:
            import psycopg
            connection = psycopg.connect(self.url, autocommit=False)
        else:
            connection = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("BEGIN IMMEDIATE")
        try:
            yield _Cursor(connection, self.postgres)
            connection.commit() if self.postgres else connection.execute("COMMIT")
        except BaseException:
            connection.rollback() if self.postgres else connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    def one(self, sql, params=()):
        with self.connection() as db:
            rows = db.execute(sql, params)
        return rows[0] if rows else None

    def all(self, sql, params=()):
        with self.connection() as db:
            return db.execute(sql, params)


class _Cursor:
    def __init__(self, connection, postgres):
        self.connection, self.postgres = connection, postgres

    def execute(self, sql, params=()):
        if self.postgres:
            sql = sql.replace("?", "%s")
        else:
            sql = sql.replace(" FOR UPDATE SKIP LOCKED", "")
        cursor = self.connection.execute(sql, params)
        try:
            return cursor.fetchall() if cursor.description else []
        finally:
            cursor.close()


def _hash(key):
    return sha256(key.encode()).hexdigest()


def create_key(db, name, hourly=200):
    key = "lm_" + secrets.token_urlsafe(24)
    with db.connection() as cursor:
        cursor.execute("INSERT INTO api_keys (hash, name, hourly, created) VALUES (?, ?, ?, ?)",
                       (_hash(key), name[:80], int(hourly), time.time()))
    return key


def enqueue(db, kind, payload, key_hash=None):
    job = uuid4().hex
    with db.connection() as cursor:
        cursor.execute("INSERT INTO jobs (id, key_hash, kind, payload, status, created) VALUES (?, ?, ?, ?, 'queued', ?)",
                       (job, key_hash, kind, json.dumps(payload), time.time()))
    return job


def claim(db, worker):
    """Take the oldest waiting job. Safe with any number of workers."""
    now = time.time()
    with db.connection() as cursor:
        cursor.execute("UPDATE jobs SET status = 'queued' WHERE status = 'running' AND started < ? AND attempts < 3",
                       (now - STALE,))
        cursor.execute("UPDATE jobs SET status = 'failed', error = ? WHERE status = 'running' AND started < ? AND attempts >= 3",
                       ("The check stopped three times.", now - STALE))
        rows = cursor.execute(
            "UPDATE jobs SET status = 'running', started = ?, worker = ?, attempts = attempts + 1 WHERE id = ("
            "SELECT id FROM jobs WHERE status = 'queued' ORDER BY created LIMIT 1 FOR UPDATE SKIP LOCKED"
            ") RETURNING id, kind, payload", (now, worker))
    return (rows[0][0], rows[0][1], json.loads(rows[0][2])) if rows else None


def score(findings):
    """0 to 100. It halves for every 25 points of problems, weighted by how badly each blocks people."""
    from .priority import SEVERITY

    weighted = sum(SEVERITY.get(finding["kind"], 1) for finding in findings)
    return round(100 / (1 + weighted / 25))


def _slim(run):
    findings = []
    for finding in run.get("findings") or []:
        evidence = {key: value for key, value in (finding.get("evidence") or {}).items() if key != "picture"}
        findings.append({**finding, **({"evidence": evidence} if "evidence" in finding else {})})
    keep = ("id", "status", "decision", "createdAt", "elapsedMs", "priority", "behaviour", "truth", "widgets",
            "unsure", "stylesMissing", "reportOnly", "events")
    result = {key: run.get(key) for key in keep}
    axe_result = (run.get("axe") or {}).get("before")
    result["axe"] = {"version": axe_result["version"], "problems": sum(item["count"] for item in axe_result["violations"])} \
        if axe_result else None
    return {**result, "findings": findings, "score": score(findings)}


def _captured(observed):
    """Keep only what Landmark Lens may send from a browser: pictures with their descriptions, and script addresses."""
    if not isinstance(observed, dict):
        return None
    pictures = []
    for image in ((observed.get("truth") or {}).get("images") or [])[:24] if isinstance(observed.get("truth"), dict) else []:
        if not isinstance(image, dict):
            continue
        data, alt = image.get("jpeg"), image.get("alt")
        if (isinstance(data, str) and isinstance(alt, str) and len(data) <= 3_000_000 and re.fullmatch(r"[A-Za-z0-9+/=]+", data)
                and image.get("format") in ("jpeg", "png", "webp") and isinstance(image.get("tagIndex"), int)):
            pictures.append({"tag": "img", "tagIndex": image["tagIndex"], "alt": alt[:200], "jpeg": data,
                             "format": image["format"], "snippet": str(image.get("snippet") or "")[:160]})
    scripts = [str(address)[:500] for address in (observed.get("scripts") or [])[:300] if isinstance(address, str)]
    return {"partial": True, "truth": {"images": pictures}, "scripts": scripts}


def process(db, workflow, job, kind, payload):
    """Run one job and store its result."""
    from . import cli, compliance, sandbox

    try:
        if kind == "url":
            fetched = sandbox.fetch(payload["url"])
            case = workflow.library.add_site(fetched["html"], url=fetched["url"], title=fetched["title"])
            run = workflow._scan(case, {}, observed=fetched.get("observed"))
            page = fetched["url"]
        elif kind == "capture":
            from .snapshot import snapshot
            html = snapshot(payload["html"], payload["url"], None, lambda address: payload.get("styles", {}).get(address))
            case = workflow.library.add_site(html, url=payload["url"], title=payload.get("title") or "")
            run = workflow._scan(case, {}, observed=payload.get("observed"))
            page = payload["url"]
        else:
            case, run = workflow.check_page({"title": payload.get("title") or "Page", "filename": payload.get("filename") or "page.html",
                                             "html": payload["html"]})
            page = payload.get("filename") or "page.html"
        result = _slim(run)
        result["page"] = page
        result["report"] = workflow.report(run["id"])
        if kind in ("url", "capture"):  # a live site: keep its visitors' contact details out of the report
            from . import guard
            result["report"] = guard.redact(result["report"])
        results = [{"page": page, "finding": finding, "fingerprint": cli.fingerprint(page, finding), "new": True,
                    "file": None, "line": None} for finding in run.get("findings") or []]
        result["sarif"] = cli.sarif(results)
        result["acr"] = compliance.render(result, page)
        with db.connection() as cursor:
            cursor.execute("UPDATE jobs SET status = 'done', result = ?, finished = ? WHERE id = ?",
                           (json.dumps(result), time.time(), job))
            if kind in ("url", "capture"):
                address = urlsplit(page)
                cursor.execute("INSERT INTO site_history (site, page, checked, problems, score, job, key_hash, public) "
                               "SELECT ?, ?, ?, ?, ?, id, key_hash, ? FROM jobs WHERE id = ?",
                               (address.hostname or "", address._replace(query="", fragment="").geturl(), time.time(),
                                len(result["findings"]), result["score"], int(kind == "url"), job))
    except Exception as exc:  # the message is shown to the person who asked; nothing secret is in it
        logging.exception("Job %s failed", job)
        message = str(exc) if exc.__class__.__name__ in ("FetchError", "WorkflowError", "ValueError") else "The check failed."
        with db.connection() as cursor:
            cursor.execute("UPDATE jobs SET status = 'failed', error = ?, finished = ? WHERE id = ?",
                           (message[:500], time.time(), job))
        _tell_github(job, payload, None, message)
        return
    _tell_github(job, payload, result, None)


def _tell_github(job, payload, result, message):
    """For a check the GitHub App started, put the outcome on the commit."""
    if not payload.get("github"):
        return
    from . import github_app

    try:
        if result is not None:
            github_app.report(job, result, payload["github"])
        else:
            github_app.failed(job, message, payload["github"])
    except Exception:  # GitHub being down never fails the check itself
        logging.exception("Couldn't post job %s to GitHub", job)


def work(db, *, once=False, idle=1.0):
    from .library import Library
    from .storage import RunStore
    from .workflow import Workflow, load_cases

    folder = tempfile.mkdtemp(prefix="landmark-worker-")
    workflow = Workflow(RunStore(folder), load_cases(paths.ROOT / "cases"), library=Library(folder))
    name = f"{socket.gethostname()}:{os.getpid()}"
    while True:
        claimed = claim(db, name)
        if claimed:
            process(db, workflow, *claimed)
        elif once:
            return
        else:
            time.sleep(idle)


class Handler(BaseHTTPRequestHandler):
    server_version = f"Landmark/{__version__}"

    def log_message(self, format_string, *arguments):
        logging.info("%s %s", self.command, self.path.split("?")[0])

    def do_OPTIONS(self):
        self._send(204, b"", "text/plain")

    def do_GET(self):
        self._safely(self._get)

    def do_POST(self):
        self._safely(self._post)

    def _safely(self, handler):
        try:
            handler()
        except ApiError as exc:
            self._json(exc.status, {"error": str(exc)})
        except Exception:
            logging.exception("Request failed")
            self._json(500, {"error": "The request failed."})

    def _key(self, count=False):
        """The caller's key. Only new checks count against the hourly limit, never reading results."""
        header = self.headers.get("Authorization", "")
        key = header[7:].strip() if header.startswith("Bearer ") else ""
        if not key:
            raise ApiError(401, "Send your API key as: Authorization: Bearer <key>.")
        db = self.server.db
        found = db.one("SELECT hash, hourly FROM api_keys WHERE hash = ? AND revoked = 0", (_hash(key),))
        if not found:
            raise ApiError(401, "That API key isn't valid.")
        if not count:
            return found[0]
        hour = int(time.time() // 3600)
        with db.connection() as cursor:
            used = cursor.execute("INSERT INTO usage (key_hash, hour, count) VALUES (?, ?, 1) ON CONFLICT (key_hash, hour) "
                                  "DO UPDATE SET count = usage.count + 1 RETURNING count", (found[0], hour))[0][0]
        if used > found[1]:
            raise ApiError(429, f"This key has used its {found[1]} checks for this hour. Try again next hour.")
        return found[0]

    def _body(self):
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > BODY_LIMIT:
            raise ApiError(413, "Send a JSON body of at most 6 MB.")
        try:
            body = json.loads(self.rfile.read(int(length)))
        except ValueError:
            raise ApiError(400, "Send a JSON object.") from None
        if not isinstance(body, dict):
            raise ApiError(400, "Send a JSON object.")
        return body

    def _post(self):
        path = self.path.split("?")[0]
        if path == "/github/webhook":
            from . import github_app
            status, body = github_app.receive(self.server.db, self.headers, self.rfile.read(
                min(int(self.headers.get("Content-Length") or 0), BODY_LIMIT)))
            self._json(status, body)
            return
        key = self._key(count=True)
        body = self._body()
        if path == "/v1/checks":
            if "url" in body:
                from .sandbox import FetchError, clean_address
                try:
                    clean_address(body["url"] if isinstance(body["url"], str) else "")
                except FetchError as exc:
                    raise ApiError(400, str(exc)) from None
                job = enqueue(self.server.db, "url", {"url": body["url"]}, key)
            elif isinstance(body.get("html"), str):
                job = enqueue(self.server.db, "page", {"html": body["html"], "filename": str(body.get("filename") or "page.html")[:120],
                                                       "title": str(body.get("title") or "Page")[:120]}, key)
            else:
                raise ApiError(400, "Send a url, or the page's html.")
        elif path == "/v1/captures":
            if not all(isinstance(body.get(name), str) for name in ("url", "html")) or not re.match(r"https?://", body["url"]):
                raise ApiError(400, "Send the page's url and html.")
            styles = body.get("styles") if isinstance(body.get("styles"), dict) else {}
            observed = _captured(body.get("observed"))
            job = enqueue(self.server.db, "capture", {"url": body["url"], "html": body["html"], "title": str(body.get("title") or "")[:120],
                                                      "styles": {str(k)[:2000]: str(v) for k, v in list(styles.items())[:200]},
                                                      "observed": observed}, key)
        else:
            raise ApiError(404, "No such route.")
        self._json(202, {"id": job, "status": "queued", "url": f"/v1/checks/{job}"})

    def _get(self):
        path = self.path.split("?")[0]
        if path == "/healthz":
            self._send(200, b"ok", "text/plain")
            return
        if match := re.fullmatch(r"/v1/badge/([\w.-]{1,200})\.svg", path):
            row = self.server.db.one("SELECT score FROM site_history WHERE site = ? AND public = 1 ORDER BY checked DESC LIMIT 1", (match[1],))
            self._send(200, badge(row[0] if row else None).encode(), "image/svg+xml")
            return
        if match := re.fullmatch(r"/v1/reports/([a-f0-9]{32})", path):
            # Checks the GitHub App started have no key: their unguessable id, linked from the commit, is the access.
            row = self.server.db.one("SELECT status, result FROM jobs WHERE id = ? AND key_hash IS NULL", (match[1],))
            if not row or not row[1]:
                raise ApiError(404, "No finished report with that id.")
            self._send(200, json.loads(row[1])["report"].encode(), "text/plain; charset=utf-8")
            return
        key = self._key()
        if match := re.fullmatch(r"/v1/checks/([a-f0-9]{32})(?:/(sarif|report|acr))?", path):
            row = self.server.db.one("SELECT status, result, error, created, finished FROM jobs WHERE id = ? AND key_hash = ?",
                                     (match[1], key))
            if not row:
                raise ApiError(404, "No check with that id for this key.")
            status, result, error, created, finished = row
            result = json.loads(result) if result else None
            if match[2]:
                if not result:
                    raise ApiError(409, f"The check is {status}.")
                if match[2] == "report":
                    self._send(200, result["report"].encode(), "text/markdown; charset=utf-8")
                elif match[2] == "acr":
                    self._send(200, result["acr"].encode(), "text/html; charset=utf-8")
                else:
                    self._json(200, result["sarif"])
                return
            if result:
                result = {key: value for key, value in result.items() if key not in ("sarif", "acr")}
            self._json(200, {"id": match[1], "status": status, "error": error,
                             "seconds": round((finished or time.time()) - created, 1), "result": result})
            return
        if match := re.fullmatch(r"/v1/sites/([\w.-]{1,200})", path):
            rows = self.server.db.all("SELECT page, checked, problems, score FROM site_history WHERE site = ? AND key_hash = ? "
                                      "ORDER BY checked DESC LIMIT 100", (match[1], key))
            self._json(200, {"site": match[1], "history": [{"page": page, "checked": checked, "problems": problems, "score": value}
                                                           for page, checked, problems, value in rows]})
            return
        raise ApiError(404, "No such route.")

    def _json(self, status, body):
        self._send(status, json.dumps(body).encode(), "application/json")

    def _send(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        # Keys travel in a header, never a cookie, so any origin (such as the Lens extension) may call the API.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def badge(value):
    label = "accessibility"
    text = "not checked" if value is None else f"{value}/100"
    color = "#9f9f9f" if value is None else "#2e7d32" if value >= 80 else "#b26a00" if value >= 50 else "#c62828"
    left, right = 92, 14 + 7 * len(text)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{left + right}" height="20" role="img" '
            f'aria-label="{label}: {escape(text)}"><title>{label}: {escape(text)}</title>'
            f'<rect width="{left}" height="20" fill="#555"/><rect x="{left}" width="{right}" height="20" fill="{color}"/>'
            f'<g fill="#fff" font-family="Verdana,DejaVu Sans,sans-serif" font-size="11">'
            f'<text x="8" y="14">{label}</text><text x="{left + 7}" y="14">{escape(text)}</text></g></svg>')


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256  # the default of 5 refuses connections as soon as clients poll in parallel


def serve(db, port, *, inline_workers=0):
    server = Server(("0.0.0.0", port), Handler)
    server.db = db
    for _ in range(inline_workers):
        threading.Thread(target=work, args=(db,), daemon=True).start()
    print(f"Landmark service on port {port}", flush=True)
    server.serve_forever()


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="landmark-service", description="Run Landmark as a hosted service.")
    commands = parser.add_subparsers(dest="command", required=True)
    api = commands.add_parser("api")
    api.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8080")))
    api.add_argument("--workers", type=int, default=int(os.environ.get("LANDMARK_INLINE_WORKERS", "0")),
                     help="also run this many workers inside the API process (small deployments)")
    worker = commands.add_parser("worker")
    worker.add_argument("--once", action="store_true", help="stop when the queue is empty")
    keys = commands.add_parser("keys")
    keys.add_argument("action", choices=["create"])
    keys.add_argument("name")
    keys.add_argument("--hourly", type=int, default=200)
    arguments = parser.parse_args(argv)
    db = Database()
    if arguments.command == "api":
        serve(db, arguments.port, inline_workers=arguments.workers)
    elif arguments.command == "worker":
        work(db, once=arguments.once)
    else:
        print(create_key(db, arguments.name, arguments.hourly))


if __name__ == "__main__":
    main()
