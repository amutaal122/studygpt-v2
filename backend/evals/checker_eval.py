"""Golden-set check of the answer checker, answer language and cross-language retrieval.

    python -m evals.checker_eval              # checker + answer language (uses the configured free LLM quota)
    python -m evals.checker_eval --retrieval  # do non-English questions find the English passage? (local model, no quota)

A missed error is worse than a false alarm: the student would see "checked" on a wrong answer.
"""

import argparse
import asyncio
import json
from pathlib import Path

from app.chat.checker import checker_messages, parse_flags
from app.chat.language import detect
from app.chat.prompt import build_messages
from app.config import get_settings
from app.llm.base import AllProvidersUnavailable, ProviderError
from app.llm.complete import complete
from app.llm.factory import get_router
from app.retrieval import Hit

DATA = Path(__file__).with_name("golden_checker.json")


def hit(text: str) -> Hit:
    values = {"text": text, "filename": "notes.pdf", "page": None, "heading": None, "document_id": "d", "chunk_id": "c",
              "score": 1.0, "similarity": 1.0, "matched_by": ["vector"], "ordinal": 0}
    return Hit(**{k: v for k, v in values.items() if k in Hit.__dataclass_fields__})


async def llm_eval(data: dict) -> int:
    router = get_router(get_settings())
    if not router.providers:
        print("no LLM provider configured")
        return 2
    gate = asyncio.Semaphore(2)

    async def judge(c: dict) -> str:
        async with gate:
            try:
                r = await complete(router, checker_messages(c["answer"], [hit(data["passages"][c["passage"]])]),
                                   max_tokens=600, temperature=0.0)
                flagged = bool(parse_flags(r.text))
            except (AllProvidersUnavailable, ProviderError, ValueError) as e:
                return f"no result ({type(e).__name__})"
        return "ok" if flagged != c["supported"] else ("missed error" if not c["supported"] else "false alarm")

    async def answer(c: dict) -> tuple[str, str]:
        async with gate:
            try:
                r = await complete(router, build_messages(c["question"], [hit(data["passages"][c["passage"]])], [],
                                                          use_sources=True), max_tokens=700)
            except (AllProvidersUnavailable, ProviderError) as e:
                return c["lang"], f"no result ({type(e).__name__})"
        return c["lang"], "ok" if detect(r.text) == c["lang"] else f"answered in {detect(r.text)}"

    cases = data["cases"]
    results = await asyncio.gather(*(judge(c) for c in cases))
    for c, r in zip(cases, results):
        if r != "ok":
            print(f"  {r}: [{c['lang']}] {c['question']}")
    count = {k: sum(r.startswith(k) for r in results) for k in ("ok", "missed error", "false alarm", "no result")}
    print(f"checker: {count} of {len(cases)}")

    one_each = list({c["lang"]: c for c in cases}.values())
    langs = await asyncio.gather(*(answer(c) for c in one_each))
    print("answer language:", dict(langs))
    return 0 if count["ok"] == len(cases) and all(r == "ok" for _, r in langs) else 1


def retrieval_eval(data: dict) -> int:
    from app.ingestion.embedder import get_embedder

    s = get_settings()
    emb = get_embedder("sentence-transformers", s.embedder_model, s.embedding_dim, s.embedder_truncate_dim, s.embedder_max_seq_length)
    names = list(data["passages"])
    vectors = emb.embed_documents([data["passages"][n] for n in names])
    questions = {(c["lang"], c["question"]): c["passage"] for c in data["cases"]}
    bad = 0
    for (lang, q), want in questions.items():
        qv = emb.embed_query(q)
        sims = {n: sum(a * b for a, b in zip(qv, v)) for n, v in zip(names, vectors)}
        best = max(sims, key=sims.get)
        ok = best == want and sims[best] >= s.chat_min_similarity
        bad += not ok
        print(f"  {'ok ' if ok else 'BAD'} {sims[want]:.2f} [{lang}] {q}")
    print(f"retrieval: {len(questions) - bad}/{len(questions)} found the right passage above {s.chat_min_similarity}")
    return int(bad > 0)


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to a code page without Urdu
    ap = argparse.ArgumentParser()
    ap.add_argument("--retrieval", action="store_true")
    args = ap.parse_args()
    golden = json.loads(DATA.read_text(encoding="utf-8"))
    raise SystemExit(retrieval_eval(golden) if args.retrieval else asyncio.run(llm_eval(golden)))
