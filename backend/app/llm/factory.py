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
        oss = s.groq_model.startswith("openai/gpt-oss")
        return OpenAICompatProvider(label, BASE_URLS["groq"], api_key, s.groq_model,
                                    extra_body={"reasoning_effort": s.groq_reasoning_effort} if oss else None,
                                    deep_body={"reasoning_effort": "medium"} if oss else None)
    if provider == "gemini":
        # Gemini's OpenAI-compatible endpoint: usage reporting in streams is not assumed, so it is estimated.
        flash = s.gemini_model.startswith("gemini-2.5-flash")  # thinks by default, which only delays easy answers
        return OpenAICompatProvider(label, BASE_URLS["gemini"], api_key, s.gemini_model, stream_usage=False,
                                    extra_body={"reasoning_effort": "none"} if flash else None,
                                    deep_body={"reasoning_effort": "low"} if flash else None)
    if provider == "openrouter":
        return OpenAICompatProvider(label, BASE_URLS["openrouter"], api_key, s.openrouter_model)
    raise ValueError(f"unknown provider {provider!r}")


def make_own_provider(s: Settings) -> OpenAICompatProvider | None:
    """Our own tutor model (Ollama or any OpenAI-compatible server), or None when it is not switched on."""
    if not (s.own_model_base_url and s.own_model_name):
        return None
    # Ollama ignores the key, but an empty "Bearer " header is not a valid header.
    return OpenAICompatProvider("studygpt", s.own_model_base_url, s.own_model_api_key or "none", s.own_model_name,
                                own=True)


def build_router(s: Settings) -> LLMRouter:
    """Our own model first when switched on, then free providers in priority order (those with a key configured)."""
    keys = {"groq": s.groq_api_key, "gemini": s.gemini_api_key, "openrouter": s.openrouter_api_key}
    providers = [make_provider(p, keys[p], s) for p in PROVIDER_ORDER if keys[p]]
    if own := make_own_provider(s):
        providers.insert(0, own)
    helper = None
    if s.groq_api_key and s.groq_gate_model and s.groq_gate_model != s.groq_model:
        small = s.model_copy(update={"groq_model": s.groq_gate_model})
        helper = make_provider("groq", s.groq_api_key, small, name="groq-gate")  # its own cooldown and usage rows
    return LLMRouter(providers, cooldown_s=s.llm_cooldown_s, first_token_timeout_s=s.llm_first_token_timeout_s,
                     helper=helper)


def get_router(s: Settings) -> LLMRouter:
    """Process-wide singleton so cooldown state is shared across requests."""
    global _router
    if _router is None:
        _router = build_router(s)
    return _router
