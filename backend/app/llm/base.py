from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol


@dataclass
class Usage:
    tokens_in: int
    tokens_out: int
    estimated: bool = False  # True when the provider did not report usage
    truncated: bool = False  # the model stopped at the length limit, not because it was finished


class ProviderError(Exception):
    """A provider call failed. `retryable` = try the next provider (rate limit, 5xx, timeout)."""

    def __init__(self, message: str, retryable: bool = True, status: int | None = None,
                 retry_after: float | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status
        self.retry_after = retry_after  # seconds the provider asked us to wait, when it said so


class AllProvidersUnavailable(Exception):
    """Every provider is failing or cooling down. Caller shows a 'busy, retry shortly' message."""


class LLMProvider(Protocol):
    name: str
    model: str

    def stream(self, messages: list[dict], *, max_tokens: int, temperature: float) -> AsyncIterator[str | Usage]:
        """Yield text tokens, then optionally one Usage. Raise ProviderError on failure."""
        ...
