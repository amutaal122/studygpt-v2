"""Choose chat_min_similarity: how well does the best passage similarity separate answerable questions
from unanswerable ones? No database needed.

    python -m evals.scope_calibration --model BAAI/bge-m3

Prints the similarity distributions, the best threshold, and the error rates at a few candidates.
Refusing an answerable question hurts the student; answering an unanswerable one risks a made-up answer.
"""

import argparse
import json
from pathlib import Path

from app.ingestion.embedder import SentenceTransformerEmbedder

DATA = Path(__file__).with_name("golden_scope.json")


def scores(embedder, data: dict) -> tuple[list[float], list[float]]:
    pv = embedder.embed_documents([p["text"] for p in data["passages"]])

    def best(q: str) -> float:
        qv = embedder.embed_query(q)  # embedded once per question
        return max(sum(a * b for a, b in zip(qv, v)) for v in pv)

    return [best(q["text"]) for q in data["in_scope"]], [best(q["text"]) for q in data["out_of_scope"]]


def sweep(pos: list[float], neg: list[float]) -> list[dict]:
    """For each candidate threshold t (refuse when similarity < t): share of answerable questions wrongly
    refused, and share of unanswerable questions wrongly answered."""
    rows = []
    for t in sorted({round(x, 3) for x in pos + neg}):
        rows.append({"t": t, "wrongly_refused": sum(s < t for s in pos) / len(pos),
                     "wrongly_answered": sum(s >= t for s in neg) / len(neg)})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="BAAI/bge-m3")
    args = ap.parse_args()
    data = json.loads(DATA.read_text(encoding="utf-8"))
    pos, neg = scores(SentenceTransformerEmbedder(args.model), data)
    pos.sort(), neg.sort()
    q = lambda xs, p: xs[min(len(xs) - 1, int(p * len(xs)))]  # noqa: E731
    print(f"answerable   n={len(pos)} min={pos[0]:.3f} p10={q(pos, .1):.3f} median={q(pos, .5):.3f}")
    print(f"unanswerable n={len(neg)} median={q(neg, .5):.3f} p90={q(neg, .9):.3f} max={neg[-1]:.3f}")
    rows = sweep(pos, neg)
    best = min(rows, key=lambda r: (r["wrongly_refused"] * 2 + r["wrongly_answered"], r["t"]))  # refusing good questions costs 2x
    print(f"\nbest (refusal of a good question weighted 2x): t={best['t']}  refused-wrongly={best['wrongly_refused']:.0%} answered-wrongly={best['wrongly_answered']:.0%}")
    print("\n   t    wrongly refused   wrongly answered")
    for t in (0.35, 0.40, 0.45, 0.50, 0.55, 0.60):
        r = sweep_at(pos, neg, t)
        print(f"{t:5.2f}   {r[0]:>10.0%}   {r[1]:>14.0%}")


def sweep_at(pos, neg, t):
    return sum(s < t for s in pos) / len(pos), sum(s >= t for s in neg) / len(neg)


if __name__ == "__main__":
    main()
