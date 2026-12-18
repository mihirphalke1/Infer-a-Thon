"""Transport to Superlinked SIE: a self-hosted loopback server or SIE Serverless.

Precedence:
1. ``LANDMARK_SIE_URL``: a self-hosted SIE server on loopback (no API key).
2. ``SIE_API_KEY``: SIE Serverless at ``https://api.superlinked.com`` (Bearer token).
3. Neither: callers fall back to exact recorded responses or abstain.

The API key is read from the environment on each call, sent only to the fixed
Serverless origin, and never logged, returned or stored.
"""

import http.client
import json
import math
import os
from pathlib import Path
import random
import ssl
import time
from urllib.parse import quote, urlsplit


LOCAL_ENV = "LANDMARK_SIE_URL"
KEY_ENV = "SIE_API_KEY"
SERVERLESS_HOST = "api.superlinked.com"
SERVERLESS_ORIGIN = f"https://{SERVERLESS_HOST}"
MAX_RESPONSE = 8 * 1024 * 1024


class SIEError(ValueError):
    """SIE was unreachable or returned something Landmark will not trust."""


def loopback_target(base_url):
    origin = urlsplit(base_url)
    if (
        origin.scheme != "http"
        or origin.hostname not in {"127.0.0.1", "::1"}
        or origin.username is not None
        or origin.password is not None
        or origin.path not in {"", "/"}
        or origin.query
        or origin.fragment
        or origin.port == 0
    ):
        raise ValueError(f"{LOCAL_ENV} must be a loopback HTTP origin, e.g. http://127.0.0.1:8080")
    return origin.hostname, origin.port


def target():
    """Return the configured SIE deployment, or None when no live SIE is configured."""
    local = os.getenv(LOCAL_ENV)
    if local:
        host, port = loopback_target(local)
        return {"kind": "local", "host": host, "port": port, "label": "Live SIE (self-hosted)"}
    if os.getenv(KEY_ENV, "").strip():
        return {"kind": "serverless", "host": SERVERLESS_HOST, "port": 443, "label": "Live SIE Serverless"}
    return None


def _tls_context():
    """Verified TLS. Falls back to a known CA bundle when Python ships without one (python.org macOS builds)."""
    context = ssl.create_default_context()
    if context.cert_store_stats()["x509_ca"] == 0 and not os.getenv("SSL_CERT_FILE"):
        try:
            import certifi
            bundle = certifi.where()
        except ImportError:
            bundle = "/etc/ssl/cert.pem"
        if Path(bundle).is_file():
            context.load_verify_locations(bundle)
    return context


def _connection(deployment, timeout):
    if deployment["kind"] == "serverless":
        return http.client.HTTPSConnection(deployment["host"], 443, timeout=timeout, context=_tls_context())
    return http.client.HTTPConnection(deployment["host"], deployment["port"], timeout=timeout)


_RETRY = {429, 502, 503, 504}


def call(path, body=None, *, deployment=None, timeout=30, attempts=4, most=MAX_RESPONSE):
    """Send one JSON request and return (decoded body, lower-cased headers).

    A busy or restarting model (429, 502, 503, 504) is tried again after about 1, 3 and 6 seconds,
    with a little jitter so parallel calls don't all come back at once. Every SIE request Landmark
    makes is safe to repeat.
    """
    for attempt in range(attempts):
        try:
            return _call_once(path, body, deployment=deployment, timeout=timeout, most=most)
        except _Busy:
            if attempt == attempts - 1:
                raise SIEError(f"SIE {path.split('?')[0]} is busy") from None
            time.sleep((1, 3, 6, 10)[min(attempt, 3)] * random.uniform(0.8, 1.2))


class _Busy(Exception):
    pass


def _call_once(path, body=None, *, deployment=None, timeout=30, most=MAX_RESPONSE):
    deployment = deployment or target()
    if deployment is None:
        raise SIEError("No live SIE deployment is configured")
    headers = {"Accept": "application/json"}
    if deployment["kind"] == "serverless":
        key = os.getenv(KEY_ENV, "").strip()
        if not key:
            raise SIEError(f"{KEY_ENV} is not set")
        headers["Authorization"] = f"Bearer {key}"
    connection = _connection(deployment, timeout)
    try:
        if body is None:
            connection.request("GET", path, headers=headers)
        else:
            headers["Content-Type"] = "application/json"
            connection.request("POST", path, json.dumps(body).encode("utf-8"), headers)
        response = connection.getresponse()
        payload = response.read(most + 1)
        if response.status in _RETRY:
            raise _Busy()
        if response.status != 200:
            raise SIEError(f"SIE {path.split('?')[0]} returned HTTP {response.status}")
        if len(payload) > most:
            raise SIEError("SIE response exceeds the expected size")
        return json.loads(payload), {name.lower(): value for name, value in response.getheaders()}
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
        raise SIEError(f"SIE request failed: {type(exc).__name__}") from None
    finally:
        connection.close()


def ready(model, *, deployment=None, timeout=5):
    """True when the deployment answers and knows ``model``."""
    deployment = deployment or target()
    if deployment is None:
        return False
    try:
        if deployment["kind"] == "local":
            connection = _connection(deployment, timeout)
            try:
                connection.request("GET", "/readyz")
                response = connection.getresponse()
                if response.status != 200 or response.read(32).strip().lower() != b"ok":
                    return False
            finally:
                connection.close()
        if deployment["kind"] == "serverless":
            listing, _ = call("/v1/models", deployment=deployment, timeout=timeout)
            return any(isinstance(m, dict) and m.get("id") == model for m in listing.get("data", []))
        info, _ = call(f"/v1/models/{quote(model, safe='/')}", deployment=deployment, timeout=timeout)
        return isinstance(info, dict) and info.get("name") == model
    except (SIEError, OSError, http.client.HTTPException, ValueError):
        return False


def score(model, query, texts, *, deployment=None, timeout=60):
    """Cross-encoder relevance for each text, in input order (SIE ``/v1/score``)."""
    body = {"query": {"text": query}, "items": [{"id": f"c{index}", "text": text} for index, text in enumerate(texts)]}
    response, headers = call(f"/v1/score/{quote(model, safe='/')}", body, deployment=deployment, timeout=timeout)
    if not isinstance(response, dict) or response.get("model") != model:
        raise SIEError("SIE scored with an unexpected model")
    scores = [None] * len(texts)
    for entry in response.get("scores") or []:
        item_id, value = entry.get("item_id"), entry.get("score")
        index = int(item_id[1:]) if isinstance(item_id, str) and item_id[:1] == "c" and item_id[1:].isdigit() else -1
        if not 0 <= index < len(texts) or scores[index] is not None:
            raise SIEError("SIE returned an invalid item id")
        if type(value) not in {int, float} or not math.isfinite(value):
            raise SIEError("SIE returned an invalid score")
        scores[index] = float(value)
    if any(value is None for value in scores):
        raise SIEError("SIE did not score every item")
    return scores, headers


def encode(model, texts, *, is_query, deployment=None, timeout=120):
    """Dense embeddings for each text, in input order (SIE ``/v1/encode``)."""
    body = {"items": [{"text": text} for text in texts],
            "params": {"output_types": ["dense"], "options": {"is_query": bool(is_query)}}}
    response, headers = call(f"/v1/encode/{quote(model, safe='/')}", body, deployment=deployment, timeout=timeout)
    items = response.get("items") if isinstance(response, dict) else None
    if response.get("model") != model or not isinstance(items, list) or len(items) != len(texts):
        raise SIEError("SIE did not embed every item")
    vectors = []
    for item in items:
        dense = item.get("dense") if isinstance(item, dict) else None
        values = dense.get("values") if isinstance(dense, dict) else dense
        if not isinstance(values, list) or not values or not all(
                type(v) in {int, float} and math.isfinite(v) for v in values):
            raise SIEError("SIE returned an invalid embedding")
        vectors.append([float(v) for v in values])
    if len({len(vector) for vector in vectors}) != 1:
        raise SIEError("SIE returned embeddings of different sizes")
    return vectors, headers
