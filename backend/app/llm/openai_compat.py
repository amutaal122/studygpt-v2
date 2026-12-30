"""Streaming client for OpenAI-compatible chat endpoints (Groq, OpenRouter, Gemini's compat endpoint)."""

import copy
import json
from collections.abc import AsyncIterator

import httpx

from app.llm.base import ProviderError, Usage


def _seconds(value: str | None) -> float | None:
    """Retry-After as seconds. Its date form is not used by these providers, so it is ignored."""
    try:
        return float(value) if value else None
    except ValueError:
        return None


class OpenAICompatProvider:
    def __init__(self, name: str, base_url: str, api_key: str, model: str, *, stream_usage: bool = True,
                 timeout: float = 60.0, transport: httpx.AsyncBaseTransport | None = None,
                 extra_body: dict | None = None, own: bool = False, deep_body: dict | None = None):
        self.name, self.model = name, model
        self.own = own  # our own model: streamed tutor answers only, and any failure falls back (app/llm/router.py)
        self._extra = extra_body or {}  # provider-specific request fields, e.g. reasoning_effort
        self._deep = deep_body or {}  # fields that replace those when a question needs more thought
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        self._stream_usage = stream_usage
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0), transport=transport)

    def deeper(self) -> "OpenAICompatProvider":
        other = copy.copy(self)  # shares the HTTP client
        other._extra = {**self._extra, **self._deep}
        return other

    async def stream(self, messages: list[dict], *, max_tokens: int, temperature: float) -> AsyncIterator[str | Usage]:
        body: dict = {"model": self.model, "messages": messages, "stream": True,
                      "max_tokens": max_tokens, "temperature": temperature, **self._extra}
        if self._stream_usage:
            body["stream_options"] = {"include_usage": True}
        cut = False
        try:
            async with self._client.stream("POST", self._url, headers=self._headers, json=body) as resp:
                if resp.status_code != 200:
                    await resp.aread()
                    retryable = resp.status_code in (408, 409, 425, 429) or resp.status_code >= 500
                    # Never include the response body in the message: it may echo request content.
                    raise ProviderError(f"{self.name} returned HTTP {resp.status_code}", retryable, resp.status_code,
                                        _seconds(resp.headers.get("retry-after")))
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        return
                    try:
                        data = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    if data.get("error"):
                        raise ProviderError(f"{self.name} stream error", retryable=True)
                    for choice in data.get("choices") or []:
                        cut = cut or choice.get("finish_reason") == "length"
                        text = (choice.get("delta") or {}).get("content")
                        if text:
                            yield text
                    if data.get("usage"):
                        u = data["usage"]
                        yield Usage(int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0)), truncated=cut)
        except httpx.TimeoutException as e:
            raise ProviderError(f"{self.name} timed out", retryable=True) from e
        except httpx.TransportError as e:
            raise ProviderError(f"{self.name} connection failed: {type(e).__name__}", retryable=True) from e

    async def aclose(self) -> None:
        await self._client.aclose()
