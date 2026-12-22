import asyncio

from app.llm.base import ProviderError, Usage


class FakeProvider:
    """Scriptable LLM provider. No network."""

    def __init__(self, name="fake", model="m1", tokens=("Hello", " world"), usage: Usage | None = None,
                 fail_before: ProviderError | None = None, fail_after_n: int | None = None, delay: float = 0.0):
        self.name, self.model = name, model
        self.tokens, self.usage = list(tokens), usage
        self.fail_before, self.fail_after_n, self.delay = fail_before, fail_after_n, delay
        self.calls = 0
        self.last_messages: list[dict] | None = None

    async def stream(self, messages, *, max_tokens, temperature):
        self.calls += 1
        self.last_messages = messages
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail_before:
            raise self.fail_before
        for i, t in enumerate(self.tokens):
            if self.fail_after_n is not None and i == self.fail_after_n:
                raise ProviderError("boom mid-stream", retryable=True)
            yield t
        if self.usage:
            yield self.usage


class ScriptedProvider:
    """Returns one scripted full response per call (the last one repeats). Records every prompt it receives."""

    def __init__(self, responses: list[str], name="scripted", model="m1", fail_on_call: set[int] | None = None):
        self.name, self.model = name, model
        self.responses, self.fail_on_call = responses, fail_on_call or set()
        self.calls = 0
        self.prompts: list[list[dict]] = []

    async def stream(self, messages, *, max_tokens, temperature):
        self.prompts.append(messages)
        i = self.calls
        self.calls += 1
        if i in self.fail_on_call:
            raise ProviderError("scripted failure", retryable=True, status=503)
        yield self.responses[min(i, len(self.responses) - 1)]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t
