"""Provider router: ordered fallback with a per-provider cooldown (simple circuit breaker).

Fallback happens only BEFORE the first token reaches the caller. After that, the answer is committed to
one provider; a mid-stream failure is raised to the caller instead of silently restarting.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from app.llm.base import AllProvidersUnavailable, LLMProvider, ProviderError, Usage

log = logging.getLogger("studygpt.llm")


@dataclass
class Started:
    """First item of every stream: which provider/model is answering."""

    provider: str
    model: str


REJECTED_KEY_COOLDOWN_S = 3600.0  # a wrong key stays wrong: do not pay a failed round trip every minute

MAX_RETRY_AFTER_S = 3600.0


class LLMRouter:
    def __init__(self, providers: list[LLMProvider], cooldown_s: float = 60.0,
                 first_token_timeout_s: float = 25.0, clock: Callable[[], float] = time.monotonic,
                 helper: LLMProvider | None = None):
        self.providers = providers
        self.helper = helper  # a small model for the study-only check, tried before the others
        self._cooldown_s = cooldown_s
        self._first_token_timeout = first_token_timeout_s
        self._clock = clock
        self._blocked_until: dict[str, float] = {}

    def avoiding(self, name: str | None) -> "LLMRouter":
        """Same providers and cooldowns, but `name` goes last: a second opinion from a different model if there is one."""
        r = LLMRouter(sorted(self.providers, key=lambda p: p.name == name), self._cooldown_s, self._first_token_timeout, self._clock)
        r._blocked_until = self._blocked_until
        return r

    def for_gate(self) -> "LLMRouter":
        """The small helper model first, then the hosted chain."""
        if self.helper is None:
            return self
        r = LLMRouter([self.helper, *self.hosted().providers], self._cooldown_s, self._first_token_timeout, self._clock)
        r._blocked_until = self._blocked_until
        return r

    def deeper(self) -> "LLMRouter":
        """Same providers and cooldowns, with each model asked to think harder where it can."""
        r = LLMRouter([p.deeper() if hasattr(p, "deeper") else p for p in self.providers], self._cooldown_s,
                      self._first_token_timeout, self._clock)
        r._blocked_until = self._blocked_until
        return r

    def hosted(self) -> "LLMRouter":
        """Without our own model: it has only been compared as a tutor, so it must not gate, check or generate."""
        r = LLMRouter([p for p in self.providers if not getattr(p, "own", False)], self._cooldown_s,
                      self._first_token_timeout, self._clock)
        r._blocked_until = self._blocked_until
        return r

    def _available(self) -> list[LLMProvider]:
        now = self._clock()
        return [p for p in self.providers if self._blocked_until.get(p.name, 0.0) <= now]

    @staticmethod
    def _wait(e: ProviderError) -> float | None:
        """How long to leave a provider alone. A used-up daily limit asks for many minutes, a busy minute for seconds."""
        if e.status in (401, 403):
            return REJECTED_KEY_COOLDOWN_S
        if e.retry_after is not None and 0 <= e.retry_after < float("inf"):
            return min(max(e.retry_after, 1.0), MAX_RETRY_AFTER_S)
        return None

    def _trip(self, provider: LLMProvider, reason: str, seconds: float | None = None) -> None:
        seconds = self._cooldown_s if seconds is None else seconds
        self._blocked_until[provider.name] = self._clock() + seconds
        log.warning("llm provider %s cooling down for %.0fs: %s", provider.name, seconds, reason)

    async def stream(self, messages: list[dict], *, max_tokens: int = 1024,
                     temperature: float = 0.2) -> AsyncIterator[Started | str | Usage]:
        candidates = self._available()
        if not candidates:
            raise AllProvidersUnavailable("all providers are cooling down")
        for provider in candidates:
            own = getattr(provider, "own", False)
            agen = provider.stream(messages, max_tokens=max_tokens, temperature=temperature)
            try:
                first = await asyncio.wait_for(agen.__anext__(), self._first_token_timeout)
            except StopAsyncIteration:
                first = None
            except asyncio.TimeoutError:
                self._trip(provider, "no first token in time")
                await agen.aclose()
                continue
            except ProviderError as e:
                # A rejected key is that provider's problem only, and so is anything from our own server
                # (Ollama answers 404 when the model is not pulled).
                if not own and not e.retryable and e.status not in (401, 403):
                    raise
                self._trip(provider, str(e), self._wait(e))
                continue
            if own and (first is None or isinstance(first, Usage)):  # it answered with nothing
                self._trip(provider, "empty answer")
                await agen.aclose()
                continue
            yield Started(provider.name, provider.model)
            if first is not None:
                yield first
            try:
                async for item in agen:
                    yield item
            except ProviderError as e:
                self._trip(provider, f"mid-stream: {e}")
                raise
            return
        raise AllProvidersUnavailable("every provider failed")
