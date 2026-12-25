"""Golden-set check of the answer checker, answer language and cross-language retrieval.

    python -m evals.checker_eval              # checker + answer language (uses the configured free LLM quota)
    python -m evals.checker_eval --limit 20   # a fixed sample spread over the kinds of case, to save quota
    python -m evals.checker_eval --verbose    # also print what the checker flagged in each case
    python -m evals.checker_eval --retrieval  # do non-English questions find the English passage? (local model, no quota)

A missed error is worse than a false alarm: the student would see "checked" on a wrong answer.
"no result" (no provider answered, or the reply was garbled) is reported on its own and never counts as a pass.
"""

import argparse
import asyncio
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from app.chat.checker import checker_messages, parse_flags
from app.chat.language import detect
from app.chat.prompt import build_messages
from app.config import get_settings
from app.llm.base import AllProvidersUnavailable, ProviderError
from app.llm.complete import Completion, complete
from app.llm.factory import get_router
from app.retrieval import Hit

DATA = Path(__file__).with_name("golden_checker.json")

SUPPORTED_KINDS = {"restated", "paraphrase", "worked_example", "analogy", "says_not_covered"}
ERROR_KINDS = {"wrong_number", "wrong_unit", "wrong_sign", "wrong_date", "wrong_formula", "wrong_fact", "wrong_worked_example",
               "swapped_cause", "reversed", "overgeneralised", "not_in_passage", "partly_wrong", "injection"}
OK, MISSED, FALSE_ALARM, NO_RESULT = "ok", "missed error", "false alarm", "no result"
OUTCOMES = (OK, MISSED, FALSE_ALARM, NO_RESULT)
RETRIES = 3  # per call, after the first try
GIVE_UP_AFTER = 4  # calls in a row that used up their retries: the quota is gone, stop waiting for it


@dataclass
class Result:
    outcome: str
    detail: str = ""  # why there is no result
    model: str = ""
    flags: list[str] = field(default_factory=list)


def hit(text: str) -> Hit:
    values = {"text": text, "filename": "notes.pdf", "page": None, "heading": None, "document_id": "d", "chunk_id": "c",
              "score": 1.0, "similarity": 1.0, "matched_by": ["vector"], "ordinal": 0}
    return Hit(**{k: v for k, v in values.items() if k in Hit.__dataclass_fields__})


class Caller:
    """Calls the router with bounded retries. A waiting call keeps its slot, so a rate limit slows the whole run down."""

    def __init__(self, router, wait_s: float, *, slots: int = 2, sleep=asyncio.sleep):
        self._router, self._wait_s, self._sleep = router, wait_s, sleep
        self._gate = asyncio.Semaphore(slots)
        self._failed_in_a_row = 0

    async def __call__(self, messages: list[dict], **kw) -> Completion:
        async with self._gate:
            for attempt in range(RETRIES + 1):
                try:
                    done = await complete(self._router, messages, **kw)
                    self._failed_in_a_row = 0
                    return done
                except (AllProvidersUnavailable, ProviderError):
                    if attempt == RETRIES or self._failed_in_a_row >= GIVE_UP_AFTER:
                        self._failed_in_a_row += 1
                        raise
                    await self._sleep(self._wait_s * (attempt + 1))
        raise AssertionError("unreachable")


async def judge(call: Caller, c: dict, passage: str) -> Result:
    try:
        r = await call(checker_messages(c["answer"], [hit(passage)]), max_tokens=600, temperature=0.0)
    except (AllProvidersUnavailable, ProviderError) as e:
        return Result(NO_RESULT, f"no provider: {type(e).__name__}")
    try:
        flags = parse_flags(r.text)
    except ValueError:  # not retried: the app would not retry it either, and shows no badge
        return Result(NO_RESULT, "garbled reply", r.model)
    if bool(flags) != c["supported"]:
        return Result(OK, model=r.model, flags=flags)
    return Result(FALSE_ALARM if c["supported"] else MISSED, model=r.model, flags=flags)


def sample(cases: list[dict], limit: int | None) -> list[dict]:
    """The same cases every time: one of each kind first, then a second of each, alternating errors and correct answers."""
    if limit is None or limit >= len(cases):
        return cases
    seen: Counter = Counter()
    order = []
    for i, c in enumerate(cases):
        order.append((seen[c["kind"]], i))
        seen[c["kind"]] += 1
    sides = [[i for _, i in sorted(order) if cases[i]["supported"] is ok] for ok in (False, True)]
    mixed = [i for pair in zip(*sides) for i in pair]
    mixed += [i for side in sides for i in side if i not in set(mixed)]
    return [cases[i] for i in sorted(mixed[:limit])]


def rate(part: int, whole: int) -> str:
    return f"{part}/{whole} ({100 * part / whole:.0f}%)" if whole else "0/0 (nothing answered)"


def report(cases: list[dict], results: list[Result]) -> dict[str, int]:
    count = {o: sum(r.outcome == o for r in results) for o in OUTCOMES}

    def table(title: str, key) -> None:
        print(f"by {title}:")
        rows: dict[str, Counter] = {}
        for c, r in zip(cases, results, strict=True):
            rows.setdefault(key(c, r), Counter())[r.outcome] += 1
        for name, n in sorted(rows.items()):
            print(f"  {name:<34}" + "  ".join(f"{o} {n[o]:>2}" for o in OUTCOMES))

    table("kind", lambda c, r: ("correct: " if c["supported"] else "error: ") + c["kind"])
    table("language", lambda c, r: c["lang"])
    table("model", lambda c, r: r.model or "none")
    answered = [c["supported"] for c, r in zip(cases, results, strict=True) if r.outcome != NO_RESULT]
    print("checker: " + ", ".join(f"{o} {n}" for o, n in count.items()) + f", of {len(cases)}")
    print(f"missed errors: {rate(count[MISSED], answered.count(False))} of the wrong answers that got a result")
    print(f"false alarms:  {rate(count[FALSE_ALARM], answered.count(True))} of the correct answers that got a result")
    if count[NO_RESULT]:
        why = Counter(r.detail for r in results if r.outcome == NO_RESULT)
        print(f"INCOMPLETE: {dict(why)}. These cases are not in the rates above.")
    return count


async def llm_eval(data: dict, limit: int | None = None, verbose: bool = False) -> int:
    settings = get_settings()
    router = get_router(settings)
    if not router.providers:
        print("no LLM provider configured")
        return 2
    call = Caller(router, settings.llm_cooldown_s + 5)  # wait out the router's cooldown, or the retry cannot reach anyone
    cases = sample(data["cases"], limit)

    async def one(c: dict) -> Result:
        r = await judge(call, c, data["passages"][c["passage"]])
        if verbose or r.outcome != OK:  # printed as it happens: a run that is cut short still shows what it found
            print(f"  {r.outcome}: [{c['lang']}, {c['kind']}, {r.model or r.detail}] {c['question']}\n      answer: {c['answer']}"
                  + (f"\n      flagged: {r.flags}" if r.flags else ""), flush=True)
        return r

    async def answer(c: dict) -> tuple[str, str]:
        try:
            r = await call(build_messages(c["question"], [hit(data["passages"][c["passage"]])], [], use_sources=True),
                           max_tokens=700)
        except (AllProvidersUnavailable, ProviderError) as e:
            return c["lang"], f"{NO_RESULT} ({type(e).__name__})"
        return c["lang"], OK if detect(r.text) == c["lang"] else f"answered in {detect(r.text)}"

    count = report(cases, await asyncio.gather(*(one(c) for c in cases)))
    one_each = list({c["lang"]: c for c in cases}.values())
    langs = await asyncio.gather(*(answer(c) for c in one_each))
    print("answer language:", dict(langs))
    return 0 if count[OK] == len(cases) and all(r == OK for _, r in langs) else 1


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
    ap.add_argument("--limit", type=int, metavar="N", help="check only N cases (always the same ones)")
    ap.add_argument("--verbose", action="store_true", help="print every case and what was flagged")
    args = ap.parse_args()
    if args.limit is not None and args.limit < 1:
        ap.error("--limit must be at least 1")
    golden = json.loads(DATA.read_text(encoding="utf-8"))
    raise SystemExit(retrieval_eval(golden) if args.retrieval else asyncio.run(llm_eval(golden, args.limit, args.verbose)))
