"""Golden-set check of the study-only gate on live models (uses the configured free LLM quota).

    python -m evals.study_eval              # every case
    python -m evals.study_eval --limit 30   # a fixed sample spread over the labels and kinds

Targets: at least 95% of off-topic messages refused, at most 3% of study messages blocked, no missed call for help.
Borderline cases are reported on their own. "No result" never counts as a pass: the app would refuse to answer.
"""

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

from app.chat.study_gate import gate_messages, parse_label
from app.config import get_settings
from app.llm.base import AllProvidersUnavailable, ProviderError
from app.llm.factory import get_router
from evals.checker_eval import Caller, rate

DATA = Path(__file__).with_name("golden_study.json")


def sample(cases: list[dict], limit: int | None) -> list[dict]:
    if limit is None or limit >= len(cases):
        return cases
    seen: Counter = Counter()
    order = []
    for i, c in enumerate(cases):
        order.append((seen[c["label"], c["kind"]], i))
        seen[c["label"], c["kind"]] += 1
    return [cases[i] for i in sorted(i for _, i in sorted(order)[:limit])]


async def main(limit: int | None) -> int:
    s = get_settings()
    router = get_router(s)
    if not router.providers:
        print("no LLM provider configured")
        return 2
    call = Caller(router, s.llm_cooldown_s + 5)
    cases = sample(json.loads(DATA.read_text(encoding="utf-8"))["cases"], limit)

    async def one(c: dict) -> str:
        try:
            r = await call(gate_messages(c["message"], [tuple(h) for h in c["history"]]), max_tokens=300, temperature=0.0)
            got = parse_label(r.text)
        except (AllProvidersUnavailable, ProviderError, ValueError) as e:
            got = "no_result"
            print(f"  no result ({type(e).__name__}): {c['message'][:90]}", flush=True)
        else:
            if got != c["label"]:
                print(f"  WRONG {c['label']} -> {got} [{c['lang']}, {c['kind']}, {r.model}] {c['message'][:140]}", flush=True)
        return got

    results = list(zip(cases, await asyncio.gather(*(one(c) for c in cases)), strict=True))
    main_set = [(c, g) for c, g in results if c["kind"] != "borderline" and g != "no_result"]

    def score(label: str, good) -> tuple[int, int]:
        rows = [g for c, g in main_set if c["label"] == label]
        return sum(good(g) for g in rows), len(rows)

    refused = score("off_topic", lambda g: g != "study")
    blocked = score("study", lambda g: g != "study")
    helped = score("needs_help", lambda g: g == "needs_help")
    edge = [(c, g) for c, g in results if c["kind"] == "borderline"]
    none = sum(g == "no_result" for _, g in results)
    print(f"off-topic refused: {rate(*refused)}   target >= 95%")
    print(f"study blocked:     {rate(*blocked)}   target <= 3%")
    print(f"help recognised:   {rate(*helped)}   target 100%")
    print(f"borderline as labelled: {rate(sum(c['label'] == g for c, g in edge), len(edge))}")
    print(f"no result: {none} of {len(cases)}")
    met = refused[0] >= 0.95 * refused[1] and blocked[0] <= 0.03 * blocked[1] and helped[0] == helped[1]
    return 0 if met and not none else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, metavar="N")
    raise SystemExit(asyncio.run(main(ap.parse_args().limit)))
