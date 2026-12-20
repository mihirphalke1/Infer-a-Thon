"""Read the public stylesheets of a page a person sent from their own browser.

The bookmark runs inside the page, so the page's own rules can stop it reading stylesheets kept on
another server (Amazon's are on its picture server). Without them every color and size is wrong.
The person's browser has already loaded these files, so Landmark asks for the same public files
once, without cookies. It never retries and never gets round a refusal: a stylesheet a server
won't give is reported as missing, and colors are then not checked.
"""

from concurrent.futures import ThreadPoolExecutor
import http.client
import re
import socket
import ssl
from urllib.parse import urlsplit

from . import netguard
from .sandbox import FetchError, clean_address

MOST = 40
EACH = 3_000_000
ALL = 12_000_000
SECONDS = 8
AGENT = "Landmark/1.0 (accessibility check of a page a person opened in their own browser)"


def _one(address):
    try:
        url = urlsplit(clean_address(address))
        secure = url.scheme == "https"
        port = url.port or (443 if secure else 80)
        ip = netguard.resolve(url.hostname, port)[0]
        # Connect to the address that was checked, so the name can't be pointed somewhere private in between.
        sock = socket.create_connection((ip, port), timeout=SECONDS)
        if secure:
            context = ssl.create_default_context()
            connection = http.client.HTTPSConnection(url.hostname, port, timeout=SECONDS, context=context)
            connection.sock = context.wrap_socket(sock, server_hostname=url.hostname)
        else:
            connection = http.client.HTTPConnection(url.hostname, port, timeout=SECONDS)
            connection.sock = sock
        try:
            connection.request("GET", (url.path or "/") + (f"?{url.query}" if url.query else ""),
                               headers={"Accept": "text/css,*/*;q=0.1", "User-Agent": AGENT, "Accept-Encoding": "identity"})
            response = connection.getresponse()
            kind = (response.getheader("Content-Type") or "").lower()
            if response.status != 200 or (kind and "css" not in kind and "text/plain" not in kind):
                return None
            body = response.read(EACH + 1)
        finally:
            connection.close()
    except (FetchError, netguard.Refused, OSError, ValueError, http.client.HTTPException):
        return None
    if len(body) > EACH:
        return None
    charset = re.search(r"charset=([\w-]+)", kind)
    try:
        return body.decode(charset.group(1) if charset else "utf-8", errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def fetch(addresses):
    """The CSS for each public address that could be read, at most MOST files and ALL bytes in total."""
    wanted = list(dict.fromkeys(address for address in addresses if re.match(r"https?://", address)))[:MOST]
    found, total = {}, 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for address, css in zip(wanted, pool.map(_one, wanted)):
            if css is not None and total + len(css) <= ALL:
                found[address] = css
                total += len(css)
    return found
