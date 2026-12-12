"""A small proxy that lets the sandboxed browser reach the public internet and nothing else.

Chromium sends every request here, including ones for localhost. The guard looks each name up
itself, refuses the connection if any answer is a private, local or reserved address, and then
connects to the exact address it checked. Because the browser never does its own lookup, a site
can't pass the check and then switch its name to point at a private machine (DNS rebinding).
"""

import ipaddress
import select
import socket
from socketserver import StreamRequestHandler, ThreadingTCPServer
from threading import Lock, Thread
from time import monotonic
from urllib.parse import urlsplit

PORTS = {80, 443}
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class Refused(Exception):
    """The address is not on the public internet."""


def is_public(address):
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if inner is None and ip in _NAT64:
            inner = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            return is_public(str(inner))
    return (ip.is_global and not ip.is_multicast and not ip.is_private and not ip.is_reserved
            and not ip.is_loopback and not ip.is_link_local and not ip.is_unspecified)


def resolve(host, port):
    """Public addresses for a host. One private answer is enough to refuse the whole name."""
    answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(answer[4][0] for answer in answers))
    if not addresses or not all(is_public(address) for address in addresses):
        raise Refused(host)
    return addresses


class Guard(ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, *, max_bytes=60 * 1024 * 1024, max_connections=400, seconds=60, test_hosts=()):
        self.max_bytes, self.max_connections = max_bytes, max_connections
        self.deadline = monotonic() + seconds
        self.test_hosts = frozenset(test_hosts)  # "127.0.0.1:port", used only by the test suite
        self.refused, self.received, self.connections = [], 0, 0
        self.lock = Lock()
        super().__init__(("127.0.0.1", 0), _Tunnel)

    @property
    def address(self):
        return f"http://127.0.0.1:{self.server_address[1]}"

    def __enter__(self):
        Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.shutdown()
        self.server_close()

    def handle_error(self, request, client_address):
        pass  # A dropped connection is normal here, and nothing about the page is logged.

    def connect(self, host, port):
        with self.lock:
            self.connections += 1
            if self.connections > self.max_connections or monotonic() > self.deadline:
                raise Refused(host)
        if f"{host}:{port}" in self.test_hosts:
            return socket.create_connection((host, port), timeout=10)
        if port not in PORTS:
            self.refused.append(host)
            raise Refused(host)
        try:
            addresses = resolve(host, port)
        except Refused:
            self.refused.append(host)
            raise
        error = None
        for address in addresses[:4]:
            try:
                return socket.create_connection((address, port), timeout=10)
            except OSError as exc:
                error = exc
        raise error

    def count(self, size):
        with self.lock:
            self.received += size
            return self.received <= self.max_bytes and monotonic() <= self.deadline


class _Tunnel(StreamRequestHandler):
    timeout = 15

    def handle(self):
        request = self.rfile.readline(16384).decode("latin-1").split()
        headers = []
        while (line := self.rfile.readline(65536)) not in (b"\r\n", b"\n", b""):
            headers.append(line)
            if len(headers) > 200:
                return
        if len(request) != 3:
            return
        method, target, _ = request
        try:
            if method == "CONNECT":
                host, _, port = target.rpartition(":")
                upstream = self.server.connect(host.strip("[]"), int(port))
            elif method in ("GET", "HEAD"):
                url = urlsplit(target)
                if url.scheme != "http" or not url.hostname:
                    raise Refused(target)
                upstream = self.server.connect(url.hostname, url.port or 80)
            else:
                raise Refused(target)
        except (Refused, OSError, ValueError, UnicodeError):
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nX-Landmark-Guard: refused\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        with upstream:
            if method == "CONNECT":
                self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            else:
                path = (url.path or "/") + (f"?{url.query}" if url.query else "")
                kept = [line for line in headers if not line.lower().startswith((b"proxy-", b"connection:"))]
                upstream.sendall(f"{method} {path} HTTP/1.1\r\n".encode("latin-1") + b"".join(kept) + b"Connection: close\r\n\r\n")
            self._relay(upstream)

    def _relay(self, upstream):
        pair = {self.connection: upstream, upstream: self.connection}
        while True:
            ready, _, _ = select.select(list(pair), [], [], 20)
            if not ready:
                return
            for source in ready:
                data = source.recv(65536)
                if not data or (source is upstream and not self.server.count(len(data))):
                    return
                pair[source].sendall(data)
