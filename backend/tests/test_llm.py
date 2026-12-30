import json

import httpx
import pytest

from app.config import Settings
from app.llm.base import AllProvidersUnavailable, ProviderError, Usage
from app.llm.complete import complete
from app.llm.factory import build_router
from app.llm.openai_compat import OpenAICompatProvider
from app.llm.router import LLMRouter, Started
from tests.fakes import Clock, FakeProvider


async def collect(router, **kw):
    return [x async for x in router.stream([{"role": "user", "content": "hi"}], **kw)]


def retryable(msg="429"):
    return ProviderError(msg, retryable=True, status=429)


async def test_router_streams_started_tokens_and_usage():
    p = FakeProvider("a", tokens=["x", "y"], usage=Usage(5, 2))
    out = await collect(LLMRouter([p]))
    assert out == [Started("a", "m1"), "x", "y", Usage(5, 2)]


async def test_fallback_before_first_token_and_cooldown_then_recovery():
    clock = Clock()
    bad, good = FakeProvider("bad", fail_before=retryable()), FakeProvider("good", tokens=["ok"])
    r = LLMRouter([bad, good], cooldown_s=60, clock=clock)

    assert (await collect(r))[0] == Started("good", "m1")
    assert bad.calls == 1
    await collect(r)
    assert bad.calls == 1  # cooling down: not retried
    clock.t += 61
    await collect(r)
    assert bad.calls == 2  # cooldown over: tried again


async def test_non_retryable_error_is_raised_not_swallowed():
    bad = FakeProvider("bad", fail_before=ProviderError("bad request", retryable=False, status=400))
    good = FakeProvider("good")
    with pytest.raises(ProviderError):
        await collect(LLMRouter([bad, good]))
    assert good.calls == 0


async def test_no_fallback_after_first_token():
    flaky, other = FakeProvider("flaky", tokens=["a", "b"], fail_after_n=1), FakeProvider("other")
    got = []
    with pytest.raises(ProviderError):
        async for item in LLMRouter([flaky, other]).stream([{"role": "user", "content": "x"}]):
            got.append(item)
    assert "a" in got and other.calls == 0  # answer is committed to one provider


async def test_all_providers_failing_then_cooling_down():
    clock = Clock()
    r = LLMRouter([FakeProvider("a", fail_before=retryable()), FakeProvider("b", fail_before=retryable())],
                  clock=clock)
    with pytest.raises(AllProvidersUnavailable):
        await collect(r)
    with pytest.raises(AllProvidersUnavailable):  # immediate: nothing is hammered during cooldown
        await collect(r)


async def test_first_token_timeout_falls_back():
    slow, fast = FakeProvider("slow", delay=1.0), FakeProvider("fast", tokens=["z"])
    out = await collect(LLMRouter([slow, fast], first_token_timeout_s=0.05))
    assert out[0] == Started("fast", "m1")


# --- OpenAI-compatible client over a mocked transport -------------------------------------------------

def sse(*events: dict, done=True) -> bytes:
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events)
    return (body + ("data: [DONE]\n\n" if done else "")).encode()


def provider(handler, **kw):
    return OpenAICompatProvider("p", "https://example.test/v1", "sk-secret", "model-x",
                                transport=httpx.MockTransport(handler), **kw)


async def run(p):
    return [x async for x in p.stream([{"role": "user", "content": "q"}], max_tokens=50, temperature=0.1)]


async def test_openai_compat_parses_tokens_and_usage_and_sends_expected_request():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"], seen["auth"], seen["body"] = str(request.url), request.headers["authorization"], json.loads(request.content)
        return httpx.Response(200, content=sse(
            {"choices": [{"delta": {"role": "assistant"}}]},
            {"choices": [{"delta": {"content": "Hel"}}]},
            {"choices": [{"delta": {"content": "lo"}}]},
            {"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 3}},
        ), headers={"content-type": "text/event-stream"})

    out = await run(provider(handler))
    assert out == ["Hel", "lo", Usage(11, 3)]
    assert seen["url"] == "https://example.test/v1/chat/completions"
    assert seen["auth"] == "Bearer sk-secret"
    assert seen["body"]["stream"] is True and seen["body"]["model"] == "model-x"
    assert seen["body"]["stream_options"] == {"include_usage": True}


async def test_openai_compat_can_skip_stream_usage_option():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, content=sse({"choices": [{"delta": {"content": "x"}}]}))

    await run(provider(handler, stream_usage=False))
    assert "stream_options" not in seen["body"]


@pytest.mark.parametrize("status,retry", [(429, True), (500, True), (503, True), (400, False), (401, False)])
async def test_openai_compat_maps_http_errors_and_never_leaks_body(status, retry):
    def handler(request):
        return httpx.Response(status, text="SECRET-BODY-ECHOING-THE-PROMPT")

    with pytest.raises(ProviderError) as e:
        await run(provider(handler))
    assert e.value.retryable is retry and e.value.status == status
    assert "SECRET-BODY" not in str(e.value) and "sk-secret" not in str(e.value)


async def test_openai_compat_maps_transport_errors_to_retryable():
    def handler(request):
        raise httpx.ConnectError("no route")

    with pytest.raises(ProviderError) as e:
        await run(provider(handler))
    assert e.value.retryable is True


async def test_openai_compat_ignores_garbage_lines_and_raises_on_stream_error_payload():
    def ok(request):
        return httpx.Response(200, content=b": keepalive\n\ndata: not-json\n\n" + sse(
            {"choices": [{"delta": {"content": "fine"}}]}))

    assert await run(provider(ok)) == ["fine"]

    def err(request):
        return httpx.Response(200, content=sse({"error": {"message": "overloaded"}}))

    with pytest.raises(ProviderError):
        await run(provider(err))


async def test_a_rejected_key_falls_back_to_the_next_provider():
    bad = FakeProvider("groq", fail_before=ProviderError("groq returned HTTP 401", retryable=False, status=401))
    router = LLMRouter([bad, FakeProvider("gemini", tokens=["ok"])])
    out = [x async for x in router.stream([{"role": "user", "content": "q"}])]
    assert out[0].provider == "gemini" and "ok" in out


async def test_a_rejected_key_is_left_alone_for_an_hour_not_a_minute():
    clock = Clock()
    bad = FakeProvider("groq", fail_before=ProviderError("groq returned HTTP 401", retryable=False, status=401))
    router = LLMRouter([bad, FakeProvider("gemini", tokens=["ok"])], cooldown_s=60, clock=clock)
    ask = lambda: router.stream([{"role": "user", "content": "q"}])  # noqa: E731
    [x async for x in ask()]
    clock.t += 120
    [x async for x in ask()]
    assert bad.calls == 1
    clock.t += 3600
    [x async for x in ask()]
    assert bad.calls == 2


# --- our own tutor model --------------------------------------------------------------------------------

def own_provider(**kw) -> FakeProvider:
    p = FakeProvider("studygpt", **kw)
    p.own = True
    return p


def test_own_model_is_off_unless_url_and_name_are_both_set():
    base = {"jwt_secret": "x" * 32, "groq_api_key": "k", "_env_file": None}
    for extra in ({}, {"own_model_base_url": "http://localhost:11434/v1"}, {"own_model_name": "studygpt-tutor"}):
        assert [p.name for p in build_router(Settings(**base, **extra)).providers] == ["groq"]
    on = build_router(Settings(**base, own_model_base_url="http://localhost:11434/v1", own_model_name="studygpt-tutor"))
    assert [(p.name, p.own) for p in on.providers] == [("studygpt", True), ("groq", False)]
    assert on.providers[0].model == "studygpt-tutor"


@pytest.mark.parametrize("broken", [
    {"fail_before": ProviderError("HTTP 404", retryable=False, status=404)},  # model not pulled
    {"fail_before": ProviderError("connection failed", retryable=True)},  # server not running
    {"tokens": []},
    {"tokens": [], "usage": Usage(3, 0)},
    {"delay": 1.0},
])
async def test_own_model_failure_falls_back_to_hosted(broken):
    router = LLMRouter([own_provider(**broken), FakeProvider("groq", tokens=["ok"])], first_token_timeout_s=0.05)
    out = await collect(router)
    assert out == [Started("groq", "m1"), "ok"]


async def test_complete_never_uses_our_own_model():
    own, groq = own_provider(tokens=["mine"]), FakeProvider("groq", tokens=["hosted"])
    router = LLMRouter([own, groq])
    assert (await collect(router))[1] == "mine"  # streamed tutor answers do
    assert (await complete(router, [{"role": "user", "content": "q"}])).text == "hosted"
    assert (await complete(router.avoiding("groq"), [{"role": "user", "content": "q"}])).text == "hosted"
    assert own.calls == 1
    with pytest.raises(AllProvidersUnavailable):  # no hosted model: fail closed, never check with itself
        await complete(LLMRouter([own]), [{"role": "user", "content": "q"}])
