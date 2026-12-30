import pytest

from app.chat.prompt import needs_thinking
from app.config import Settings
from app.llm.factory import make_provider
from app.llm.router import LLMRouter


@pytest.mark.parametrize("q", ["Solve x^2 = 9", "What is 12 × 13?", "How far does it travel in 3 s at 4 m/s from 2 m?",
                               "Prove that root 2 is irrational"])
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
