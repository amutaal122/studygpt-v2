from app.config import Settings
from app.llm.openai_compat import OpenAICompatProvider
from app.llm.router import LLMRouter

_router: LLMRouter | None = None


def build_router(s: Settings) -> LLMRouter:
    """Free providers in priority order; only those with a key configured."""
    providers = []
    if s.groq_api_key:
        providers.append(OpenAICompatProvider(
            "groq", "https://api.groq.com/openai/v1", s.groq_api_key, s.groq_model,
            # gpt-oss is a reasoning model: reasoning tokens count against max_tokens, so keep them small.
            extra_body={"reasoning_effort": s.groq_reasoning_effort} if s.groq_model.startswith("openai/gpt-oss") else None))
    if s.gemini_api_key:
        # Gemini's OpenAI-compatible endpoint: usage reporting in streams is not assumed, so it is estimated.
        providers.append(OpenAICompatProvider(
            "gemini", "https://generativelanguage.googleapis.com/v1beta/openai", s.gemini_api_key,
            s.gemini_model, stream_usage=False))
    if s.openrouter_api_key:
        providers.append(OpenAICompatProvider(
            "openrouter", "https://openrouter.ai/api/v1", s.openrouter_api_key, s.openrouter_model))
    return LLMRouter(providers, cooldown_s=s.llm_cooldown_s, first_token_timeout_s=s.llm_first_token_timeout_s)


def get_router(s: Settings) -> LLMRouter:
    """Process-wide singleton so cooldown state is shared across requests."""
    global _router
    if _router is None:
        _router = build_router(s)
    return _router
