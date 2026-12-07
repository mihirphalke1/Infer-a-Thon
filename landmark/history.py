"""Find the upstream Bootstrap pull requests that fixed the most similar accessibility issues.

SIE ``/v1/encode`` embeds the report (granite on self-hosted SIE, Snowflake Arctic on SIE
Serverless, which does not host granite), and Landmark ranks a snapshot of 290 merged twbs/bootstrap accessibility pull requests by cosine similarity
against a document index built with the same model. On 67 real issues, adding an SIE
cross-encoder reranking stage did not improve on dense retrieval (evaluation/history-results.json),
so self-hosted runs use the single dense stage. On SIE Serverless, a Qwen3 reranker over the
top 20 raised Recall@1 from 61.2% to 70.1% (evaluation/history-results-serverless.json), so
Serverless runs use both stages.

Without a live SIE deployment, results replay only from exact recorded SIE responses.
"""

import array
import base64
import hashlib
import json
import math
from pathlib import Path

from . import sie


ROOT = Path(__file__).resolve().parents[1]
CORPUS_PATH = ROOT / "evidence" / "history" / "bootstrap-a11y.json"
INDEX_PATH = ROOT / "evidence" / "history" / "index.json"
RECORDING_PATH = ROOT / "evidence" / "history" / "recorded.json"
EMBED_MODEL = "ibm-granite/granite-embedding-english-r2"  # self-hosted SIE and recordings
SERVERLESS_EMBED_MODEL = "Snowflake/snowflake-arctic-embed-l-v2.0"  # hosted on SIE Serverless
SERVERLESS_RERANK_MODEL = "Qwen/Qwen3-Reranker-0.6B"  # reranks the Serverless shortlist
SHORTLIST = 20  # candidates passed to optional rerankers in the benchmark
RESULTS = 3
DOC_CHARS = 700
QUERY_CHARS = 600


def document_text(pr):
    return f'{pr["title"]}. {pr["text"]}'[:DOC_CHARS]


def query_text(title, body=""):
    return f"{title}. {body}".strip(" .")[:QUERY_CHARS] if body else title[:QUERY_CHARS]


def corpus():
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))["corpus"]


def corpus_digest(documents):
    texts = json.dumps([[pr["pr"], document_text(pr)] for pr in documents], ensure_ascii=False)
    return hashlib.sha256(texts.encode("utf-8")).hexdigest()


def pack(vectors):
    flat = array.array("f", (value for vector in vectors for value in vector))
    if flat.itemsize != 4:
        raise ValueError("float32 is required")
    return base64.b64encode(flat.tobytes()).decode("ascii")


def unpack(blob, dim):
    flat = array.array("f")
    flat.frombytes(base64.b64decode(blob))
    return [flat[index:index + dim] for index in range(0, len(flat), dim)]


def normalize(vector):
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def embed_model_for(deployment):
    return SERVERLESS_EMBED_MODEL if deployment and deployment["kind"] == "serverless" else EMBED_MODEL


def rerank_model_for(deployment):
    return SERVERLESS_RERANK_MODEL if deployment and deployment["kind"] == "serverless" else None


def index_path(model=EMBED_MODEL):
    if model == EMBED_MODEL:
        return INDEX_PATH
    return INDEX_PATH.with_name("index-" + "".join(c if c.isalnum() else "-" for c in model.lower()) + ".json")


def load_index(model=EMBED_MODEL):
    data = json.loads(index_path(model).read_text(encoding="utf-8"))
    documents = corpus()
    if (data["model"] != model or data["corpusSha256"] != corpus_digest(documents)
            or data["prs"] != [pr["pr"] for pr in documents]):
        raise ValueError("The precedent index does not match the corpus snapshot")
    vectors = unpack(data["vectors"], data["dim"])
    if len(vectors) != len(documents):
        raise ValueError("The precedent index is incomplete")
    return documents, [normalize(vector) for vector in vectors], data


def shortlist(query_vector, vectors, size=SHORTLIST):
    query = normalize(query_vector)
    sims = [sum(a * b for a, b in zip(query, vector)) for vector in vectors]
    order = sorted(range(len(vectors)), key=lambda index: sims[index], reverse=True)[:size]
    return order, sims


def recording_key(query):
    content = json.dumps({"query": query, "embed": EMBED_MODEL}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _results(documents, order, sims, rerank=None):
    results = []
    for i in order[:RESULTS]:
        item = {"pr": documents[i]["pr"], "title": documents[i]["title"], "url": documents[i]["url"],
                "mergedAt": documents[i]["mergedAt"], "similarity": round(sims[i], 6)}
        if rerank is not None:
            item["rerankScore"] = round(rerank[i], 6)
        results.append(item)
    return results


def live_search(query, documents, vectors, deployment=None, model=None):
    """Embed the report with SIE and return the closest precedents plus the raw SIE output."""
    deployment = deployment or sie.target()
    model = model or embed_model_for(deployment)
    (query_vector,), headers = sie.encode(model, [query], is_query=True, deployment=deployment)
    rerank_model = rerank_model_for(deployment) if model == embed_model_for(deployment) else None
    if rerank_model is None:
        order, sims = shortlist(query_vector, vectors, size=RESULTS)
        rerank = None
    else:
        candidates, sims = shortlist(query_vector, vectors, size=SHORTLIST)
        scores, _ = sie.score(rerank_model, query, [document_text(documents[i]) for i in candidates],
                              deployment=deployment)
        rerank = dict(zip(candidates, scores))
        order = sorted(candidates, key=lambda i: rerank[i], reverse=True)
    raw = {"queryVector": pack([query_vector]), "dim": len(query_vector),
           "top": [documents[i]["pr"] for i in order[:RESULTS]],
           "servedBy": headers.get("x-sie-served-by") or deployment["kind"]}
    return _results(documents, order, sims, rerank), raw


def find(report):
    """Return SIE-retrieved upstream precedents for a report; fails closed to an empty list."""
    unavailable = {"mode": "unavailable", "embedModel": EMBED_MODEL, "results": [], "corpusSize": 0}
    if not isinstance(report, str) or not report.strip():
        return unavailable
    query = query_text(report.strip())
    try:
        deployment = sie.target()
        model = embed_model_for(deployment)
        unavailable["embedModel"] = model
        documents, vectors, _ = load_index(model)
        if deployment is not None:
            results, _ = live_search(query, documents, vectors, deployment, model)
            mode = "live" if deployment["kind"] == "local" else "serverless"
        else:
            entry = json.loads(RECORDING_PATH.read_text(encoding="utf-8"))["entries"][recording_key(query)]
            if entry["query"] != query:
                return unavailable
            (query_vector,) = unpack(entry["queryVector"], entry["dim"])
            order, sims = shortlist(list(query_vector), vectors, size=RESULTS)
            if [documents[i]["pr"] for i in order] != entry["top"]:
                return unavailable
            results, mode = _results(documents, order, sims), "recorded"
        return {"mode": mode, "embedModel": model, "rerankModel": rerank_model_for(deployment),
                "results": results, "corpusSize": len(documents)}
    except (OSError, ValueError, KeyError, TypeError, sie.SIEError):
        return unavailable
