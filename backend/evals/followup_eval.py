"""Do follow-up questions find the right passage? Recall@3 with and without the topic from the conversation.

    python -m evals.followup_eval --model BAAI/bge-m3      (needs about 2 GB of free memory; checked first)
    python -m evals.followup_eval --model hash             (word overlap only: English is the only fair part)

Vector search only, no database and no model calls. "passes" is the share of cases whose best similarity reaches
chat_min_similarity: high is good for questions the passages answer, low is good for "unrelated".
"""

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

from app.chat.followup import plan_search
from app.ingestion.embedder import CachedQueryEmbedder, Embedder
from evals.retrieval_eval import _dot, build_embedder

HERE = Path(__file__).parent
MIN_FREE_GB = 2.5


def load_data() -> dict:
    data = json.loads((HERE / "golden_followups.json").read_text(encoding="utf-8"))
    data["passages"] = json.loads((HERE / "golden_scope.json").read_text(encoding="utf-8"))["passages"]
    return data


def evaluate(embedder: Embedder, data: dict, threshold: float) -> list[dict]:
    """One row per case, with the rank of the right passage and whether the threshold is reached, both ways."""
    passages = data["passages"]
    pvecs = embedder.embed_documents([p["text"] for p in passages])

    def search(query: str) -> tuple[list[int], float]:
        qv = embedder.embed_query(query)
        sims = [_dot(qv, v) for v in pvecs]
        order = sorted(range(len(sims)), key=sims.__getitem__, reverse=True)
        return order, sims[order[0]]

    rows = []
    for case in data["cases"]:
        plan = plan_search(case["message"], [("user", h) for h in case["history"]])
        plain = search(case["message"])
        planned = search(plan.query)
        if not plan.supported([passages[i]["text"] for i in planned[0]]):  # the same fallback as chat/service.py
            planned = plain
        row = {k: case[k] for k in ("id", "kind", "lang", "message")}
        for name, (order, top) in (("before", plain), ("after", planned)):
            rank = next((r for r, i in enumerate(order, 1) if passages[i]["id"] == case["passage"]), None)
            row[name] = {"rank": rank, "top": top, "passes": top >= threshold}
        rows.append(row)
    return rows


def summary(rows: list[dict], by: str = "kind") -> dict[str, dict]:
    groups = defaultdict(list)
    for r in rows:
        groups[r[by]].append(r)
    out = {}
    for name, rs in groups.items():
        out[name] = {"n": len(rs)}
        for side in ("before", "after"):
            out[name][side] = {"recall@3": sum((r[side]["rank"] or 99) <= 3 for r in rs) / len(rs),
                               "recall@1": sum(r[side]["rank"] == 1 for r in rs) / len(rs),
                               "passes": sum(r[side]["passes"] for r in rs) / len(rs)}
    return out


def free_gb() -> float | None:
    try:
        import psutil
        return psutil.virtual_memory().available / 1e9
    except ImportError:
        pass
    try:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("total", "avail", "a", "b", "c", "d", "e")]

        st = Status(length=ctypes.sizeof(Status))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
        return st.avail / 1e9
    except AttributeError:  # not Windows
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="hash")
    ap.add_argument("--threshold", type=float, default=0.47)  # chat_min_similarity
    args = ap.parse_args()
    if args.model != "hash" and (free := free_gb()) is not None and free < MIN_FREE_GB:
        raise SystemExit(f"Not loading {args.model}: {free:.1f} GB free, {MIN_FREE_GB} GB needed.")
    emb = CachedQueryEmbedder(build_embedder(args.model, None))
    t0 = time.time()
    rows = evaluate(emb, load_data(), args.threshold)
    for by in ("kind", "lang"):
        print(f"\n{by:14} {'n':>3}  {'R@3 before':>10} {'after':>6}  {'R@1 before':>10} {'after':>6}  {'passes before':>13} {'after':>6}")
        part = rows if by == "kind" else [r for r in rows if r["kind"] in ("follow_up", "mixed")]
        for name, v in summary(part, by).items():
            cells = [v[s][m] for m in ("recall@3", "recall@1", "passes") for s in ("before", "after")]
            print(f"{name:14} {v['n']:>3}  {cells[0]:>10.2f} {cells[1]:>6.2f}  {cells[2]:>10.2f} {cells[3]:>6.2f}  {cells[4]:>13.2f} {cells[5]:>6.2f}")
    print(f"\nmeasured in {time.time() - t0:.1f}s. Cases still missed, or passing without an answer:")
    for r in rows:
        a = r["after"]
        if (r["kind"] == "unrelated" and a["passes"]) or (r["kind"] != "unrelated" and ((a["rank"] or 99) > 3 or not a["passes"])):
            print(f"  {r['id']:4} {r['kind']:12} {r['lang']}  rank {r['before']['rank']} -> {a['rank']}  top {r['before']['top']:.2f} -> {a['top']:.2f}")
            if a["passes"] and not r["before"]["passes"]:
                print("       ^ passes only because of the added topic")


if __name__ == "__main__":
    main()
