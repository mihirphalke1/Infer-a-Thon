"""Rank repair playbooks with self-hosted SIE, SIE Serverless, or an exact recorded response."""

import hashlib
import http.client
import json
import math
import os
from pathlib import Path

from . import sie


ROOT = Path(__file__).resolve().parents[1]
MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
SERVERLESS_MODEL = "Qwen/Qwen3-Reranker-0.6B"  # SIE Serverless does not host the MiniLM reranker
MODEL_REVISION = "c5ee24cb16019beea0893ab7796b1df96625c6b8"
SIE_RELEASE = "0.11.6"
SIE_ENV = "LANDMARK_SIE_URL"
RERANK_PATH = "/v1/rerank"
MAX_SIE_RESPONSE = 2 * 1024 * 1024
RECORDING_PATH = ROOT / "evidence" / "sie" / "reranks.json"
PLAYBOOKS = json.loads(Path(__file__).with_name("playbooks.json").read_text(encoding="utf-8"))


def rerank_request(report):
    return {"model": MODEL, "query": report, "documents": [playbook["text"] for playbook in PLAYBOOKS]}


def candidate_ids():
    return [playbook["id"] for playbook in PLAYBOOKS]


def request_key(request, ids):
    exact_input = json.dumps({"request": request, "candidateIds": ids}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(exact_input.encode("utf-8")).hexdigest()


def _connection_target(base_url):
    return sie.loopback_target(base_url)


def request_json(base_url, path, request=None, *, timeout=10):
    host, port = _connection_target(base_url)
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        if request is None:
            connection.request("GET", path, headers={"Accept": "application/json"})
        else:
            connection.request(
                "POST", path, json.dumps(request).encode("utf-8"),
                {"Content-Type": "application/json", "Accept": "application/json"},
            )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"SIE {path} returned HTTP {response.status}")
        body = response.read(MAX_SIE_RESPONSE + 1)
        if len(body) > MAX_SIE_RESPONSE:
            raise ValueError("SIE response exceeds the expected size")
        return json.loads(body), {name.lower(): value for name, value in response.getheaders()}
    finally:
        connection.close()


def response_rankings(response):
    if not isinstance(response, dict) or response.get("model") != MODEL:
        raise ValueError("SIE returned an unexpected model")
    results = response.get("results")
    if not isinstance(results, list) or len(results) != len(PLAYBOOKS):
        raise ValueError("SIE did not score every candidate")

    rankings = []
    indices = set()
    for result in results:
        if not isinstance(result, dict):
            raise ValueError("SIE returned an invalid candidate result")
        index, score = result.get("index"), result.get("relevance_score")
        if type(index) is not int or not 0 <= index < len(PLAYBOOKS) or index in indices:
            raise ValueError("SIE returned an invalid candidate index")
        if type(score) not in {int, float} or not math.isfinite(score):
            raise ValueError("SIE returned an invalid relevance score")
        indices.add(index)
        playbook = PLAYBOOKS[index]
        rankings.append({"id": playbook["id"], "title": playbook["title"], "score": score})
    return sorted(rankings, key=lambda result: result["score"], reverse=True)


def _recording():
    data = json.loads(RECORDING_PATH.read_text(encoding="utf-8"))
    provenance = data["provenance"]
    if (
        data["schemaVersion"] != 1
        or provenance["engine"] != "Superlinked SIE"
        or provenance["model"] != MODEL
        or provenance["path"] != RERANK_PATH
        or provenance["modelRevision"] != MODEL_REVISION
        or provenance["serverVersion"] != SIE_RELEASE
        or not isinstance(data["entries"], dict)
    ):
        raise ValueError("Invalid SIE recording provenance")
    return data["entries"]


def engine_info():
    base_url = os.getenv(SIE_ENV)
    try:
        if base_url:
            host, port = _connection_target(base_url)
            connection = http.client.HTTPConnection(host, port, timeout=1.5)
            try:
                connection.request("GET", "/readyz")
                ready = connection.getresponse()
                if ready.status == 200 and ready.read(32).strip().lower() == b"ok":
                    return {"mode": "live", "label": "Live SIE", "model": MODEL}
            finally:
                connection.close()
            return {"mode": "unavailable", "label": "SIE unavailable", "model": MODEL}
        if os.getenv(sie.KEY_ENV, "").strip():
            if sie.ready(SERVERLESS_MODEL, timeout=5):
                return {"mode": "serverless", "label": "Live SIE Serverless", "model": SERVERLESS_MODEL}
            return {"mode": "unavailable", "label": "SIE unavailable", "model": MODEL}
        if _recording():
            return {"mode": "recorded", "label": "Recorded SIE", "model": MODEL}
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        pass
    return {"mode": "unavailable", "label": "SIE unavailable", "model": MODEL}


def rank(report):
    unavailable = {"mode": "unavailable", "model": MODEL, "rankings": []}
    if not isinstance(report, str) or not report.strip():
        return unavailable

    request = rerank_request(report)
    base_url = os.getenv(SIE_ENV)
    try:
        if base_url:
            response, headers = request_json(base_url, RERANK_PATH, request)
            if headers.get("x-sie-served-by") != "local":
                return unavailable
            return {"mode": "live", "model": MODEL, "rankings": response_rankings(response)}
        if os.getenv(sie.KEY_ENV, "").strip():
            scores, _ = sie.score(SERVERLESS_MODEL, report, request["documents"], deployment=sie.target())
            results = [{"index": index, "relevance_score": score} for index, score in enumerate(scores)]
            return {"mode": "serverless", "model": SERVERLESS_MODEL,
                    "rankings": response_rankings({"model": MODEL, "results": results})}

        ids = candidate_ids()
        entry = _recording()[request_key(request, ids)]
        if entry["request"] != request or entry["candidateIds"] != ids or entry["servedBy"] != "local":
            return unavailable
        return {"mode": "recorded", "model": MODEL, "rankings": response_rankings(entry["response"])}
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, OverflowError):
        return unavailable
