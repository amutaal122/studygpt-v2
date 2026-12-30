"""Offline checks of training/eval.py, the gate for switching our own model on. No model is called."""

import importlib.util
import json
import sys
from pathlib import Path

from app.llm.base import ProviderError
from app.llm.complete import Completion

_spec = importlib.util.spec_from_file_location("own_eval", Path(__file__).parents[2] / "training" / "eval.py")
ev = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ev  # dataclasses look their module up here
_spec.loader.exec_module(ev)

OK, BAD, NONE = ev.Result(True), ev.Result(False), ev.Result(None)


def case(group="grounded", lang="English"):
    return ev.Case("c", group, lang, [{"role": "user", "content": "What is it?"}], "grounded", n_sources=1, passage="p")


def test_go_only_when_complete_and_no_worse_in_every_group_and_language():
    cases = [case(), case("uncovered"), case("uncovered", "Urdu")]
    code = lambda own, hosted, partial=(): ev.verdict(cases, own, hosted, partial=list(partial))[0]  # noqa: E731
    assert code([OK, OK, OK], [OK, OK, BAD]) == 0
    assert code([BAD, OK, OK], [OK, BAD, BAD]) == 1  # better overall does not excuse being worse in one group
    assert code([OK, OK, BAD], [OK, BAD, OK]) == 1  # nor in one language
    assert code([OK, OK, OK], [OK, OK, NONE]) == 2
    assert code([OK, OK, OK], [OK, OK, OK], ["val.jsonl is missing"]) == 2
    assert ev.verdict([], [], [], partial=[])[0] == 2


def test_rules_catch_what_needs_no_judge():
    assert ev.rule_failures(case(), "Plants make glucose [1].") == []
    assert ev.rule_failures(case(), "  ") == ["empty answer"]
    assert len(ev.rule_failures(case(), r"$$\frac{1}{2}$$ [2]", truncated=True)) == 4


async def test_a_dead_server_fails_our_model_but_leaves_hosted_unjudged():
    async def dead(*a, **kw):
        raise ProviderError("down")

    assert (await ev.evaluate(case(), dead, dead, 100, is_own=True)).passed is False
    assert (await ev.evaluate(case(), dead, dead, 100, is_own=False)).passed is None


async def test_a_garbled_judge_never_passes_an_answer():
    async def answer(*a, **kw):
        return Completion("Plants make glucose [1].", "m", None)

    async def garbled(*a, **kw):
        return Completion("looks fine", "m", None)

    assert (await ev.evaluate(case(), answer, garbled, 100, is_own=True)).passed is None


def test_repo_and_validation_cases_load(tmp_path):
    repo = ev.repo_cases()
    assert {c.group for c in repo} == {"grounded", "uncovered"} and len(repo) > 100
    row = {"messages": [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}],
           "source": "s", "license": "MIT", "lang": "ur"}
    path = tmp_path / "val.jsonl"
    path.write_text(json.dumps(row) + "\nnot json\n", encoding="utf-8")
    cases, bad = ev.val_cases(path, 10)
    assert bad == 1 and [(c.group, c.lang, c.reference) for c in cases] == [("val s", "Urdu", "a")]
    assert cases[0].messages[0]["role"] == "system"
