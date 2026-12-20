"""The Landmark GitHub App: check every preview deployment, and report on the commit.

Most teams deploy each pull request to a preview address (Vercel, Netlify, Cloudflare Pages,
their own staging). GitHub tells the App when that deployment is ready. The hosted service
then checks the live preview in its sandboxed browser and puts the result on the commit as
a status: the score, how many problems block people, and a link to the full report.

The App only reads deployment events and writes commit statuses. It never sees the code and
never pushes. To run it, register a GitHub App with:

- webhook URL ``https://YOUR-SERVICE/github/webhook`` and a webhook secret;
- permissions: Deployments (read), Commit statuses (read and write);
- events: Deployment status.

Then set ``GITHUB_WEBHOOK_SECRET``, ``GITHUB_APP_ID`` and ``GITHUB_APP_PRIVATE_KEY`` (the PEM
text) on the service and its workers.
"""

import hashlib
import hmac
import json
import os
import time
from urllib import request
from urllib.error import HTTPError, URLError

API = "https://api.github.com"
CONTEXT = "Landmark accessibility"


def verify(secret, body, signature):
    """Whether GitHub signed this body with our secret (constant-time)."""
    if not secret or not signature or not signature.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def receive(db, headers, body, *, environment=os.environ):
    """Handle one webhook delivery. Returns (HTTP status, JSON-able body)."""
    from . import service

    secret = environment.get("GITHUB_WEBHOOK_SECRET")
    if not secret:
        return 503, {"error": "The GitHub App isn't set up on this server."}
    if not verify(secret, body, headers.get("X-Hub-Signature-256")):
        return 401, {"error": "The signature doesn't match."}
    event = headers.get("X-GitHub-Event")
    try:
        payload = json.loads(body)
    except ValueError:
        return 400, {"error": "Send JSON."}
    if event == "ping":
        return 200, {"ok": True}
    if event != "deployment_status":
        return 202, {"ignored": event}
    status = payload.get("deployment_status") or {}
    deployment = payload.get("deployment") or {}
    address = status.get("environment_url") or status.get("target_url") or ""
    if status.get("state") != "success" or not address.startswith(("https://", "http://")):
        return 202, {"ignored": "not a finished deployment with an address"}
    from .sandbox import FetchError, clean_address
    try:
        clean_address(address)
    except FetchError as exc:
        return 202, {"ignored": str(exc)}
    github = {"repo": (payload.get("repository") or {}).get("full_name"), "sha": deployment.get("sha"),
              "installation": (payload.get("installation") or {}).get("id"),
              "environment": deployment.get("environment")}
    if not all((github["repo"], github["sha"], github["installation"])):
        return 400, {"error": "The event has no repository, commit or installation."}
    job = service.enqueue(db, "url", {"url": address, "github": github})
    try:
        set_status(github, "pending", f"Checking {address[:80]}", None, environment=environment)
    except GitHubError:
        pass  # the check still runs; the final status is tried again when it finishes
    return 202, {"job": job}


class GitHubError(Exception):
    pass


def _call(method, path, token, body=None, *, scheme="Bearer"):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    sent = request.Request(API + path, data=data, method=method, headers={
        "Accept": "application/vnd.github+json", "Authorization": f"{scheme} {token}",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "landmark-app", "Content-Type": "application/json"})
    try:
        with request.urlopen(sent, timeout=20) as response:
            return json.loads(response.read() or b"{}")
    except (HTTPError, URLError, TimeoutError) as exc:
        raise GitHubError(f"GitHub {method} {path} failed: {exc}") from exc


def app_token(environment=os.environ, now=None):
    """A ten-minute JSON Web Token that proves this server is the App."""
    import jwt  # PyJWT[crypto], in the "service" extra

    app_id, key = environment.get("GITHUB_APP_ID"), environment.get("GITHUB_APP_PRIVATE_KEY")
    if not app_id or not key:
        raise GitHubError("Set GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY.")
    issued = int(now or time.time()) - 60  # GitHub allows for clock drift
    return jwt.encode({"iat": issued, "exp": issued + 600, "iss": str(app_id)}, key, algorithm="RS256")


def installation_token(installation, environment=os.environ):
    response = _call("POST", f"/app/installations/{int(installation)}/access_tokens", app_token(environment))
    return response["token"]


def set_status(github, state, description, address, *, environment=os.environ):
    token = installation_token(github["installation"], environment)
    body = {"state": state, "context": CONTEXT, "description": description[:140]}
    if address:
        body["target_url"] = address
    return _call("POST", f"/repos/{github['repo']}/statuses/{github['sha']}", token, body)


def outcome(result, *, fail_at=3):
    """The commit status for a finished check: failure when anything stops people outright."""
    from .priority import SEVERITY

    findings = result.get("findings") or []
    blocking = sum(1 for finding in findings if SEVERITY.get(finding.get("kind"), 1) >= fail_at)
    state = "failure" if blocking else "success"
    text = (f"Score {result.get('score', '?')}/100: {blocking} blocking, {len(findings)} in all" if findings
            else "No problems found")
    return state, text


def report(job, result, github, *, environment=os.environ):
    """Put the finished check on the commit. Failures are logged by the caller, never retried forever."""
    state, text = outcome(result)
    public = environment.get("LANDMARK_PUBLIC_URL", "").rstrip("/")
    address = f"{public}/v1/reports/{job}" if public else None
    return set_status(github, state, text, address, environment=environment)


def failed(job, message, github, *, environment=os.environ):
    return set_status(github, "error", f"Landmark couldn't check the preview: {message}"[:140], None,
                      environment=environment)
