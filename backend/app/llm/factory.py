from app.config import Settings
from app.llm.openai_compat import OpenAICompatProvider
from app.llm.router import LLMRouter

_router: LLMRouter | None = None

PROVIDER_ORDER = ("groq", "gemini", "openrouter")
BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openrouter": "https://openrouter.ai/api/v1",
}


def make_provider(provider: str, api_key: str, s: Settings, *, name: str | None = None) -> OpenAICompatProvider:
    """One OpenAI-compatible client for `provider` with the configured model. `name` labels it in usage rows."""
    label = name or provider
    if provider == "groq":
        # gpt-oss is a reasoning model: reasoning tokens count against max_tokens, so keep them small.
        extra = {"reasoning_effort": s.groq_reasoning_effort} if s.groq_model.startswith("openai/gpt-oss") else None
        return OpenAICompatProvider(label, BASE_URLS["groq"], api_key, s.groq_model, extra_body=extra)
    if provider == "gemini":
        # Gemini's OpenAI-compatible endpoint: usage reporting in streams is not assumed, so it is estimated.
        return OpenAICompatProvider(label, BASE_URLS["gemini"], api_key, s.gemini_model, stream_usage=False)
    if provider == "openrouter":
        return OpenAICompatProvider(label, BASE_URLS["openrouter"], api_key, s.openrouter_model)
    raise ValueError(f"unknown provider {provider!r}")


def build_router(s: Settings) -> LLMRouter:
    """Free providers in priority order; only those with a key configured."""
    keys = {"groq": s.groq_api_key, "gemini": s.gemini_api_key, "openrouter": s.openrouter_api_key}
    providers = [make_provider(p, keys[p], s) for p in PROVIDER_ORDER if keys[p]]
    return LLMRouter(providers, cooldown_s=s.llm_cooldown_s, first_token_timeout_s=s.llm_first_token_timeout_s)


def get_router(s: Settings) -> LLMRouter:
    """Process-wide singleton so cooldown state is shared across requests."""
    global _router
    if _router is None:
        _router = build_router(s)
    return _router
