"""Offline checks of the answer-checker golden set and of how its results are counted. No model is called."""

import json
from collections import Counter

import pytest

from app.chat.language import detect
from app.chat.prompt import check_citations
from app.llm.base import AllProvidersUnavailable
from app.llm.router import Started
from evals.checker_eval import (DATA, ERROR_KINDS, FALSE_ALARM, GIVE_UP_AFTER, MISSED, NO_RESULT, OK, RETRIES,
                                SUPPORTED_KINDS, Caller, Result, judge, report, sample)

GOLDEN = json.loads(DATA.read_text(encoding="utf-8"))
CASES = GOLDEN["cases"]


def test_cases_are_complete_and_use_known_passages_and_kinds():
    for c in CASES:
        assert set(c) == {"lang", "passage", "question", "answer", "supported", "kind"}, c["question"]
        assert c["passage"] in GOLDEN["passages"], c["question"]
        assert type(c["supported"]) is bool, c["question"]
        assert c["kind"] in (SUPPORTED_KINDS if c["supported"] else ERROR_KINDS), c["question"]
        assert check_citations(c["answer"], 1).used == [1], f"the checker would see no source: {c['answer']}"
        assert detect(c["question"]) == c["lang"], c["question"]
    assert {c["passage"] for c in CASES} == set(GOLDEN["passages"]), "every passage is used"
    assert "machine-written" in GOLDEN["_note"].lower()


def test_cases_and_passages_are_unique():
    assert len({(c["passage"], " ".join(c["answer"].lower().split())) for c in CASES}) == len(CASES)
    assert len(set(GOLDEN["passages"].values())) == len(GOLDEN["passages"])


def test_set_is_large_and_balanced_enough_to_mean_something():
    assert len(CASES) >= 80 and len(GOLDEN["passages"]) >= 15
    assert 0.4 <= sum(c["supported"] for c in CASES) / len(CASES) <= 0.6
    for key in ("lang", "passage"):  # otherwise "always flag" would look perfect on that row
        for value in {c[key] for c in CASES}:
            assert {c["supported"] for c in CASES if c[key] == value} == {True, False}, value
    assert {c["kind"] for c in CASES} == SUPPORTED_KINDS | ERROR_KINDS


class FakeRouter:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), 0

    async def stream(self, messages, **kw):
        reply = self.replies[min(self.calls, len(self.replies) - 1)]
        self.calls += 1
        if reply is None:
            raise AllProvidersUnavailable("busy")
        yield Started("fake", "m")
        yield reply


def caller(router):
    waits = []

    async def sleep(s):
        waits.append(s)

    return Caller(router, 10, sleep=sleep), waits


CLEAN, FLAG = '{"unsupported": []}', '{"unsupported": ["a claim"]}'


@pytest.mark.parametrize("supported", [True, False])
@pytest.mark.parametrize("reply,right,wrong", [(CLEAN, True, MISSED), (FLAG, False, FALSE_ALARM)])
async def test_outcomes(supported, reply, right, wrong):
    call, _ = caller(FakeRouter(reply))
    r = await judge(call, {"answer": "x [1]", "supported": supported}, "x")
    assert r.outcome == (OK if supported is right else wrong)


@pytest.mark.parametrize("supported", [True, False])
@pytest.mark.parametrize("reply,calls", [(None, RETRIES + 1), ("looks fine to me", 1)])
async def test_no_result_is_never_a_pass_and_retries_are_bounded(supported, reply, calls):
    router = FakeRouter(reply)
    call, _ = caller(router)
    r = await judge(call, {"answer": "x [1]", "supported": supported}, "x")
    assert r.outcome == NO_RESULT and router.calls == calls


async def test_rate_limited_call_is_retried_with_growing_waits():
    call, waits = caller(FakeRouter(None, None, CLEAN))
    assert (await judge(call, {"answer": "x [1]", "supported": True}, "x")).outcome == OK
    assert waits == [10, 20]


async def test_stops_waiting_once_the_quota_is_gone():
    router = FakeRouter(None)
    call, waits = caller(router)
    for _ in range(GIVE_UP_AFTER + 5):
        assert (await judge(call, {"answer": "x [1]", "supported": True}, "x")).outcome == NO_RESULT
    assert len(waits) == GIVE_UP_AFTER * RETRIES and router.calls == GIVE_UP_AFTER * (RETRIES + 1) + 5


def test_rates_leave_out_cases_without_a_result(capsys):
    cases = [{"lang": "English", "kind": "k", "supported": s} for s in (False, False, False, True, True)]
    count = report(cases, [Result(o) for o in (MISSED, OK, NO_RESULT, OK, NO_RESULT)])
    out = capsys.readouterr().out
    assert count == {OK: 2, MISSED: 1, FALSE_ALARM: 0, NO_RESULT: 2}
    assert "missed errors: 1/2 (50%)" in out and "false alarms:  0/1 (0%)" in out and "INCOMPLETE" in out
    report(cases[:1], [Result(NO_RESULT)])
    assert "nothing answered" in capsys.readouterr().out


def test_sample_is_repeatable_and_mixed():
    picked = sample(CASES, 20)
    assert picked == sample(CASES, 20) and len(picked) == 20
    assert Counter(c["supported"] for c in picked) == {True: 10, False: 10}
    assert len({c["kind"] for c in picked}) >= 15
    assert sample(CASES, None) == sample(CASES, 10_000) == CASES
