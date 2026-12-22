"""Compare embedders on a golden multilingual retrieval set (recall@k, MRR), no database needed.

    python -m evals.retrieval_eval --models hash BAAI/bge-m3 google/embeddinggemma-2
    python -m evals.retrieval_eval --models google/embeddinggemma-2 --truncate-dim 256

A retrieved passage counts as relevant when its `topic` equals the query's `topic`
(so an Urdu query is correctly answered by the Arabic or English passage on the same topic).
`hash` is a non-semantic baseline: any real model must beat it clearly.
"""

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

from app.ingestion.embedder import Embedder, HashEmbedder, SentenceTransformerEmbedder

DATA = Path(__file__).with_name("golden_retrieval.json")


def load_data(path: Path = DATA) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))  # embeddings are normalized


def evaluate(embedder: Embedder, data: dict, ks: tuple[int, ...] = (1, 3)) -> dict:
    passages, queries = data["passages"], data["queries"]
    pvecs = embedder.embed_documents([p["text"] for p in passages])
    per_lang: dict[str, list[dict]] = defaultdict(list)
    results = []
    for q in queries:
        qvec = embedder.embed_query(q["text"])
        ranked = sorted(range(len(passages)), key=lambda i: _dot(qvec, pvecs[i]), reverse=True)
        topics = [passages[i]["topic"] for i in ranked]
        first = next((r for r, t in enumerate(topics, start=1) if t == q["topic"]), None)
        row = {"id": q["id"], "lang": q["lang"], "rank": first,
               **{f"hit@{k}": first is not None and first <= k for k in ks},
               "rr": 1.0 / first if first else 0.0}
        results.append(row)
        per_lang[q["lang"]].append(row)

    def agg(rows: list[dict]) -> dict:
        n = len(rows)
        return {"n": n, "mrr": sum(r["rr"] for r in rows) / n,
                **{f"recall@{k}": sum(r[f"hit@{k}"] for r in rows) / n for k in ks}}

    return {"overall": agg(results), "by_query_lang": {l: agg(r) for l, r in per_lang.items()},
            "failures": [r["id"] for r in results if not r["hit@1"]]}


def build_embedder(name: str, truncate_dim: int | None) -> Embedder:
    if name == "hash":
        return HashEmbedder(1024)
    return SentenceTransformerEmbedder(name, truncate_dim=truncate_dim)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["hash"])
    ap.add_argument("--truncate-dim", type=int, default=None)
    args = ap.parse_args()
    data = load_data()
    print(f"{len(data['passages'])} passages, {len(data['queries'])} queries\n")
    print(f"{'model':34} {'dim':>5} {'R@1':>6} {'R@3':>6} {'MRR':>6}  by-language R@1        load+eval s")
    for name in args.models:
        t0 = time.time()
        try:
            emb = build_embedder(name, args.truncate_dim)
        except Exception as e:  # noqa: BLE001  gated / offline / not installed
            print(f"{name:34} unavailable: {type(e).__name__}: {str(e)[:100]}")
            continue
        r = evaluate(emb, data)
        o = r["overall"]
        langs = "  ".join(f"{l}={v['recall@1']:.2f}" for l, v in sorted(r["by_query_lang"].items()))
        label = name + (f"@{args.truncate_dim}" if args.truncate_dim else "")
        print(f"{label:34} {emb.dim:>5} {o['recall@1']:>6.2f} {o['recall@3']:>6.2f} {o['mrr']:>6.2f}  "
              f"{langs:22} {time.time() - t0:>6.1f}")
        if r["failures"]:
            print(f"{'':34} missed @1: {', '.join(r['failures'])}")


if __name__ == "__main__":
    main()
