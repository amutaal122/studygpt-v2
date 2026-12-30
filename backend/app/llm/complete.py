"""Non-streaming completion on top of the router, plus tolerant JSON extraction for structured outputs."""

import json
import re
from dataclasses import dataclass

from app.llm.base import Usage
from app.llm.router import LLMRouter, Started


@dataclass
class Completion:
    text: str
    model: str
    usage: Usage
    truncated: bool = False


def estimate(n_chars: int) -> int:
    return max(1, n_chars // 4)


async def complete(router: LLMRouter, messages: list[dict], *, max_tokens: int = 1024,
                   temperature: float = 0.3) -> Completion:
    """Raises AllProvidersUnavailable / ProviderError from the router.

    Hosted models only: whatever is not a streamed tutor answer (gate, checker, quizzes...) never uses our own model."""
    if isinstance(router, LLMRouter):  # tests pass stand-ins
        router = router.hosted()
    parts: list[str] = []
    usage: Usage | None = None
    model = "unknown"
    async for item in router.stream(messages, max_tokens=max_tokens, temperature=temperature):
        if isinstance(item, Started):
            model = f"{item.provider}/{item.model}"
        elif isinstance(item, Usage):
            usage = item
        else:
            parts.append(item)
    text = "".join(parts)
    if usage is None:
        usage = Usage(estimate(sum(len(m["content"]) for m in messages)), estimate(len(text)), estimated=True)
    return Completion(text, model, usage, truncated=usage.truncated or usage.tokens_out >= max_tokens)


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_json(text: str):
    """Parse a JSON value from model output: bare JSON, ```json fences, or JSON surrounded by prose."""
    candidates = [text.strip()]
    candidates += [m.strip() for m in _FENCE.findall(text)]
    for open_c, close_c in (("{", "}"), ("[", "]")):
        i, j = text.find(open_c), text.rfind(close_c)
        if 0 <= i < j:
            candidates.append(text[i:j + 1])
    for c in candidates:
        try:
            return json.loads(c)
        except (json.JSONDecodeError, ValueError):
            continue
    raise ValueError("no valid JSON found in model output")
