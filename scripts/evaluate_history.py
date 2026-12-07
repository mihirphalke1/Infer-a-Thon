"""Benchmark precedent retrieval on real twbs/bootstrap history.

Each query is a closed accessibility issue. Its ground-truth answer is the merged pull
request that GitHub records as closing it (closingIssuesReferences). The candidates are
all pull requests in the snapshot. Compares a BM25 baseline, SIE dense retrieval, and
optionally SIE dense retrieval followed by SIE cross-encoder rerankers (--rerank MODEL).

Requires LANDMARK_SIE_URL (self-hosted) or SIE_API_KEY (Serverless).
"""

import argparse
from collections import Counter
import json
import math
import re
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from landmark import history, sie  # noqa: E402

OUTPUT = ROOT / "evaluation" / "history-results.json"


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower())


class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.docs = [Counter(tokens(doc)) for doc in docs]
        self.lengths = [sum(doc.values()) for doc in self.docs]
        self.avg = sum(self.lengths) / len(self.lengths)
        frequency = Counter(term for doc in self.docs for term in doc)
        n = len(self.docs)
        self.idf = {term: math.log(1 + (n - df + 0.5) / (df + 0.5)) for term, df in frequency.items()}
        self.k1, self.b = k1, b

    def scores(self, query):
        terms = tokens(query)
        out = []
        for doc, length in zip(self.docs, self.lengths):
            score = 0.0
            for term in terms:
                tf = doc.get(term, 0)
                if tf:
                    score += self.idf[term] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * length / self.avg))
            out.append(score)
        return out


def rank_of(answer, ordered):
    return ordered.index(answer) + 1 if answer in ordered else None


def summarize(ranks, total):
    def recall(k):
        return round(sum(1 for r in ranks if r is not None and r <= k) / total, 4)
    return {"recall@1": recall(1), "recall@3": recall(3), "recall@5": recall(5), "recall@10": recall(10),
            "mrr": round(sum(1 / r for r in ranks if r) / total, 4)}


def evaluate(rerank_models, embed_model=None):
    snapshot = json.loads(history.CORPUS_PATH.read_text(encoding="utf-8"))
    deployment = sie.target()
    if deployment is None:
        raise SystemExit("Set LANDMARK_SIE_URL or SIE_API_KEY to reach a live SIE deployment.")
    embed_model = embed_model or history.embed_model_for(deployment)
    documents, vectors, index = history.load_index(embed_model)
    prs = [pr["pr"] for pr in documents]
    queries = [q for q in snapshot["queries"] if q["fixedBy"] in prs]
    bm25 = BM25([history.document_text(pr) for pr in documents])
    ranks = {"bm25": [], "sieDense": [], **{f"sieDense+{m}": [] for m in rerank_models}}
    per_query, timings = [], []
    for query in queries:
        text = history.query_text(query["title"], query["text"])
        answer = query["fixedBy"]
        lexical = bm25.scores(text)
        bm25_order = [prs[i] for i in sorted(range(len(prs)), key=lambda i: lexical[i], reverse=True)]
        started = perf_counter()
        (qv,), _ = sie.encode(embed_model, [text], is_query=True, deployment=deployment)
        order, sims = history.shortlist(qv, vectors, size=len(vectors))
        dense_order = [prs[i] for i in order]
        row = {"issue": query["issue"], "title": query["title"], "answer": answer,
               "bm25Rank": rank_of(answer, bm25_order), "sieDenseRank": rank_of(answer, dense_order)}
        ranks["bm25"].append(row["bm25Rank"])
        ranks["sieDense"].append(row["sieDenseRank"])
        top = order[:history.SHORTLIST]
        for model in rerank_models:
            scores, _ = sie.score(model, text, [history.document_text(documents[i]) for i in top], deployment=deployment)
            reranked = [prs[i] for i, _ in sorted(zip(top, scores), key=lambda pair: pair[1], reverse=True)]
            reranked += [pr for pr in dense_order if pr not in reranked]
            row[f"rerankRank:{model}"] = rank_of(answer, reranked)
            ranks[f"sieDense+{model}"].append(row[f"rerankRank:{model}"])
        timings.append((perf_counter() - started) * 1000)
        per_query.append(row)
        print(f'#{query["issue"]:<6} bm25={row["bm25Rank"]} dense={row["sieDenseRank"]} '
              + " ".join(f'{m.split("/")[-1]}={row[f"rerankRank:{m}"]}' for m in rerank_models), file=sys.stderr)

    total = len(queries)
    timings.sort()
    return {
        "measure": "Find the merged pull request that GitHub records as closing each real accessibility issue",
        "dataset": {"repository": "twbs/bootstrap", "queries": total, "candidates": len(documents),
                    "capturedAt": snapshot["capturedAt"], "groundTruth": snapshot["groundTruth"],
                    "cleaning": snapshot["cleaning"]},
        "sie": {"deployment": deployment["kind"], "embedModel": embed_model,
                "embedModelRevision": index.get("modelRevision"), "rerankModels": rerank_models,
                "shortlist": history.SHORTLIST},
        "baseline": "BM25 (k1=1.5, b=0.75) over the same document text",
        "latencyMs": {"p50": round(timings[total // 2], 1), "p90": round(timings[int(total * 0.9)], 1)},
        "results": {name: summarize(values, total) for name, values in ranks.items()},
        "queries": per_query,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rerank", action="append", help="SIE reranker(s) to compare")
    parser.add_argument("--embed-model", help="SIE embedding model (default: per deployment)")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    result = evaluate(args.rerank or [], args.embed_model)
    args.output.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"latencyMs": result["latencyMs"], "results": result["results"]}, indent=1))


if __name__ == "__main__":
    main()
