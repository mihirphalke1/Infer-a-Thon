"""Open one public web page in a locked-down, throwaway browser and bring back a static copy.

The page is someone else's code, so it runs behind several separate walls:

* a separate process with an empty environment: no SIE key and no other secrets to read;
* a temporary home folder that is deleted afterwards, so there are no cookies, logins or history;
* Chromium's own process sandbox, switched on;
* a proxy (netguard.py) that is the browser's only way out and refuses private addresses;
* read-only requests: nothing is submitted, and downloads, pop-ups, sockets and permissions are off;
* limits on time, data, connections and page size, after which everything is stopped.

What comes back is text with every script, frame and event handler removed. It is checked later in
the usual offline browser. Landmark does not hide that it is automated or try to get round a block.
"""

import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from tempfile import mkdtemp
from threading import Lock
from urllib.parse import urlsplit, urlunsplit

SECONDS = 100
MAX_HTML = 5 * 1024 * 1024
_ONE_AT_A_TIME = Lock()
_PRIVATE_NAMES = (".local", ".localhost", ".internal", ".intranet", ".lan", ".home", ".corp", ".home.arpa", ".test", ".invalid")
_BLOCK_PAGE = re.compile(r"just a moment|attention required|access denied|robot check|are you (a )?(human|robot)|"
                         r"verify (that )?you are (a )?human|pardon our interruption|request blocked|captcha|"
                         r"security check|unusual traffic|client challenge", re.I)
# Code that only appears in the small interstitial pages of the common anti-robot services.
_CHALLENGE = re.compile(r"bm-verify=|gokuProps|awsWafCookieDomainList|cf-chl-|_cf_chl_opt|_Incapsula_Resource|captcha-delivery\.com|px-captcha")


class FetchError(Exception):
    """A plain-language reason why the page could not be brought back."""

    def __init__(self, message, *, own_browser=False):
        super().__init__(message)
        # True when the site turns robots away: the person can open it themselves and check it from their browser.
        self.own_browser = own_browser


def clean_address(address, *, test_hosts=()):
    """A normal public web address, or a FetchError that says what is wrong with it."""
    address = address.strip()
    if not address or len(address) > 2000 or re.search(r"[\s\x00-\x1f\x7f\\]", address):
        raise FetchError("Enter one web address, such as https://example.com.")
    if not re.match(r"[a-z][a-z0-9+.-]*:", address, re.I) or re.match(r"[^/:]+:\d+(/|$)", address):
        address = f"https://{address}"
    try:
        url = urlsplit(address)
        host, port = (url.hostname or "").rstrip(".").encode("idna").decode("ascii"), url.port
    except (ValueError, UnicodeError) as exc:
        raise FetchError("That doesn’t look like a web address. Try one like https://example.com.") from exc
    if url.scheme.lower() not in ("http", "https"):
        raise FetchError("Only http and https web addresses can be checked.")
    if url.username is not None or url.password is not None:
        raise FetchError("Remove the user name and password from the address.")
    if f"{host}:{port}" in test_hosts:
        return address
    if port not in (None, 80, 443):
        raise FetchError("Only the normal web ports (80 and 443) can be checked.")
    if not host or host == "localhost" or host.endswith(_PRIVATE_NAMES) or "." not in host or ":" in host \
            or re.fullmatch(r"[\d.]+|0x[0-9a-f.x]+", host):
        raise FetchError("That address isn’t a public website. Landmark only opens public websites by name.")
    return urlunsplit((url.scheme.lower(), host if port is None else f"{host}:{port}", url.path or "/", url.query, ""))


def fetch(address, *, seconds=SECONDS, test_hosts=()):
    """Return {"url", "title", "html"} for a public page, or raise FetchError."""
    address = clean_address(address, test_hosts=test_hosts)
    if not _ONE_AT_A_TIME.acquire(blocking=False):
        raise FetchError("Another website is being checked. Wait for it to finish, then try again.")
    home = mkdtemp(prefix="landmark-")
    try:
        root = str(Path(__file__).resolve().parents[1])
        worker = subprocess.Popen(
            [sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {root!r}); "
                                         "from landmark.sandbox import _worker; _worker()"],
            cwd=home, env=_environment(home), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, start_new_session=True)
        request = json.dumps({"url": address, "seconds": seconds - 15, "testHosts": list(test_hosts)})
        try:
            output, _ = worker.communicate(request.encode(), timeout=seconds)
        except subprocess.TimeoutExpired:
            raise FetchError("The website took too long to open, so Landmark stopped.") from None
        finally:
            _stop(worker, home)
        try:
            result = json.loads(output)
        except ValueError:
            raise FetchError("The website could not be opened safely, so Landmark stopped.") from None
        if "error" in result:
            raise FetchError(result["error"], own_browser=bool(result.get("ownBrowser")))
        return result
    finally:
        shutil.rmtree(home, ignore_errors=True)
        _ONE_AT_A_TIME.release()


def _environment(home):
    browsers = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if not browsers:
        folder = {"darwin": "Library/Caches", "win32": "AppData/Local"}.get(sys.platform, ".cache")
        browsers = str(Path.home() / folder / "ms-playwright")
    environment = {"PATH": os.defpath, "HOME": home, "TMPDIR": home, "PLAYWRIGHT_BROWSERS_PATH": browsers}
    for name in ("LANDMARK_CHROMIUM_SANDBOX", "SYSTEMROOT"):
        if name in os.environ:
            environment[name] = os.environ[name]
    return environment


def _stop(worker, home):
    """End the worker and any browser it left behind. Only processes using this check's own folder are touched."""
    if os.name != "posix":
        worker.kill()
        return
    for stop in (signal.SIGTERM, signal.SIGKILL):
        if worker.poll() is None:
            try:
                os.killpg(worker.pid, stop)
                worker.wait(3)
            except (ProcessLookupError, PermissionError, subprocess.TimeoutExpired):
                pass
    listing = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, check=False).stdout
    for line in listing.splitlines():
        pid, _, command = line.strip().partition(" ")
        if home in command:
            try:
                os.kill(int(pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def _worker():
    request = json.loads(sys.stdin.read())
    if os.name == "posix":
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (256 * 1024 * 1024,) * 2)
    try:
        result = _open(request["url"], request["seconds"], request["testHosts"])
    except FetchError as exc:
        result = {"error": str(exc), "ownBrowser": getattr(exc, "own_browser", False)}
    sys.stdout.write(json.dumps(result))


# Put styles that scripts added straight to the browser back into the page's own <style> tags.
_KEEP_STYLES = """() => {
    const rules = sheet => { try { return [...sheet.cssRules].map(rule => rule.cssText).join('\\n'); } catch { return ''; } };
    for (const tag of document.querySelectorAll('style')) {
        const text = tag.sheet ? rules(tag.sheet) : '';
        if (text.length > tag.textContent.length) tag.textContent = text;
    }
    for (const sheet of document.adoptedStyleSheets || []) {
        const tag = document.createElement('style');
        tag.textContent = rules(sheet);
        document.head?.append(tag);
    }
}"""


def _open(address, seconds, test_hosts):
    from playwright.sync_api import Error, TimeoutError, sync_playwright
    from . import behaviour
    from .browser import launch
    from .netguard import Guard, Refused, resolve
    from .snapshot import snapshot

    host = urlsplit(address).hostname
    if f"{host}:{urlsplit(address).port}" not in test_hosts:
        try:
            resolve(host, 443)
        except Refused:
            raise FetchError("That name points to a private network address, so Landmark won’t open it.") from None
        except OSError:
            raise FetchError(f"No website was found at {host}. Check the spelling.") from None

    with Guard(seconds=seconds, test_hosts=test_hosts) as guard, sync_playwright() as playwright:
        browser = launch(playwright, proxy={"server": guard.address, "bypass": "<-loopback>"}, args=[
            "--disable-quic", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1",  # only the guard looks names up
            "--js-flags=--max-old-space-size=512", "--disable-extensions", "--disable-sync", "--no-first-run"])
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 900}, accept_downloads=False,
                                          service_workers="block", permissions=[])
            context.set_default_timeout(15000)

            def filter_request(route):
                request = route.request
                requested.append(request.url) if len(requested) < 2000 else None
                # Pictures load so the truth check can compare them with their descriptions (see truth.py).
                if request.method not in ("GET", "HEAD", "OPTIONS") or request.resource_type in ("media", "font", "websocket"):
                    route.abort()
                else:
                    route.continue_()

            requested = []
            context.route("**/*", filter_request)
            context.route_web_socket("**/*", lambda socket: socket.close())
            page = context.new_page()
            context.on("page", lambda extra: extra.close() if extra != page else None)
            page.on("dialog", lambda dialog: dialog.dismiss())
            sheets = []
            page.on("response", lambda response: sheets.append(response)
                    if response.request.resource_type == "stylesheet" and response.ok and len(sheets) < 200 else None)
            try:
                response = page.goto(address, wait_until="domcontentloaded", timeout=30000)
            except TimeoutError:
                raise FetchError(f"{host} took too long to answer.") from None
            except Error as exc:
                raise FetchError(_explain(str(exc), host, guard)) from None
            if response is None:
                raise FetchError(f"{host} did not send a web page.")
            status, kind = response.status, response.headers.get("content-type", "")
            if response.headers.get("x-amzn-waf-action") or response.headers.get("cf-mitigated"):
                raise FetchError(_robot_check(host), own_browser=True)
            if status >= 400:
                raise FetchError(_refusal(host, status), own_browser=status in (401, 403, 429, 503))
            if kind and "html" not in kind:
                raise FetchError(f"{host} sent a file, not a web page.")
            first = response.text()
            if len(first) < 60_000 and _CHALLENGE.search(first):
                raise FetchError(_robot_check(host), own_browser=True)
            for step in (lambda: page.wait_for_load_state("networkidle", timeout=8000),
                         lambda: page.evaluate("window.scrollTo(0, document.body.scrollHeight)"),
                         lambda: page.wait_for_timeout(1200),
                         # Some pages draw their main title late. Give it a few more seconds before saying it's missing.
                         lambda: page.wait_for_function(
                             "() => document.querySelector('h1, [role=\"heading\"][aria-level=\"1\"]')", timeout=4000)):
                try:
                    step()
                except Error:
                    pass  # A busy page never goes quiet. Check what has loaded.
            styles = {}
            for sheet in sheets:
                try:
                    text, request = sheet.text()[:3 * 1024 * 1024], sheet.request
                    while request:  # a page names the first address, before any redirect
                        styles[request.url] = text
                        request = request.redirected_from
                except Error:
                    continue
            page.evaluate(_KEEP_STYLES)
            final, title = page.url, page.title()
            html = "<!doctype html>\n" + page.evaluate("document.documentElement.outerHTML")
            words = page.evaluate("(document.body?.innerText || '').trim().slice(0, 3000)")
            try:  # Use the live page, now that the copy is saved: keys, zoom, spacing, motion, forms.
                observed = behaviour.run(page, live=True)
            except Error:
                observed = None
            if observed is not None:
                observed["widgets"] = behaviour.widgets(requested)
        except Error:
            raise FetchError(f"The page at {host} stopped working while it was being read.") from None
        finally:
            browser.close()
    if len(words) < 1500 and _BLOCK_PAGE.search(f"{title}\n{words}"):
        raise FetchError(_robot_check(host), own_browser=True)
    if not words:
        raise FetchError(f"{host} sent an empty page.")
    copy = snapshot(html, final, None, styles.get)
    if len(copy.encode("utf-8", "replace")) > MAX_HTML:
        raise FetchError("The page is larger than 5 MB, which is more than Landmark checks.")
    return {"url": final, "title": title, "html": copy.encode("utf-8", "replace").decode("utf-8").replace("\x00", ""),
            "observed": observed}


_INSTEAD = ("Landmark doesn’t try to get round this, but you can check it from your own browser, "
            "with Landmark Lens or the Check with Landmark bookmark.")


def _robot_check(host):
    return f"{host} checks that visitors aren’t robots, and Landmark is one. {_INSTEAD}"


def _refusal(host, status):
    if status in (401, 403, 429, 503):
        return f"{host} refused to show its page to an automated browser (error {status}). {_INSTEAD}"
    return f"{host} has no page at that address (error {status})." if status in (404, 410) else f"{host} answered with error {status}."


def _explain(message, host, guard):
    if guard.refused and ("TUNNEL" in message or "ERR_HTTP_RESPONSE_CODE_FAILURE" in message):
        return "The website tried to send Landmark to a private network address, so Landmark stopped."
    if "CERT" in message or "SSL" in message:
        return f"The secure connection to {host} has a problem, so Landmark didn’t open it."
    if "Download is starting" in message or "ERR_ABORTED" in message:
        return f"{host} sent a file, not a web page."
    return f"{host} could not be reached."
