import pytest

from app.chat.prompt import needs_thinking
from app.config import Settings
from app.llm.base import ProviderError
from app.llm.factory import make_provider
from app.llm.openai_compat import _seconds
from app.llm.router import LLMRouter


@pytest.mark.parametrize("q", ["Solve x^2 = 9", "What is 12 × 13?", "How far does it travel in 3 s at 4 m/s from 2 m?",
                               "Prove that root 2 is irrational", "What is the pH of 0.001 M HCl?",
                               "What is the sum of the first 50 odd numbers?", "ایک مستطیل کی لمبائی 8 اور چوڑائی 5 ہے"])
def test_problems_get_more_thought(q):
    assert needs_thinking(q)


@pytest.mark.parametrize("q", ["What is photosynthesis?", "Who wrote Hamlet?", "Explain the causes of World War 1"])
def test_lookups_stay_fast(q):
    assert not needs_thinking(q)


def test_step_mode_always_thinks():
    assert needs_thinking("Explain osmosis", "steps")


def test_deeper_raises_effort_and_leaves_the_original_alone():
    s = Settings(groq_model="openai/gpt-oss-120b", groq_reasoning_effort="low")
    p = make_provider("groq", "k", s)
    router = LLMRouter([p])
    assert router.deeper().providers[0]._extra == {"reasoning_effort": "medium"}
    assert p._extra == {"reasoning_effort": "low"}


def test_wait_follows_what_the_provider_asked_for():
    wait = LLMRouter._wait
    assert wait(ProviderError("x", status=429, retry_after=864)) == 864
    assert wait(ProviderError("x", status=429, retry_after=99999)) == 3600
    assert wait(ProviderError("x", status=429)) is None  # the usual cooldown
    assert wait(ProviderError("x", status=401, retry_after=1)) == 3600
    assert _seconds("7.5") == 7.5 and _seconds("Wed, 21 Oct 2026 07:28:00 GMT") is None and _seconds(None) is None
