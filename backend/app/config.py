from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="STUDYGPT_", extra="ignore")

    database_url: str = "postgresql+asyncpg://studygpt:studygpt@localhost:5432/studygpt"
    redis_url: str = "redis://localhost:6379/0"
    # JWT verification (Supabase-compatible HS256). No default: must come from env.
    jwt_secret: str = Field(min_length=16)
    jwt_audience: str = "authenticated"
    # Newer Supabase projects sign tokens with an asymmetric key (ES256/RS256). Set the JWKS URL to accept them,
    # e.g. https://<ref>.supabase.co/auth/v1/.well-known/jwks.json. HS256 with jwt_secret keeps working.
    jwt_jwks_url: str | None = None
    jwt_issuer: str | None = None  # when set, tokens must carry this `iss`
    # Browser origins allowed to call the API (the Next.js frontend).
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    upload_dir: str = "uploads"
    allowed_extensions: tuple[str, ...] = ("pdf", "doc", "docx", "ppt", "pptx", "txt")
    embedding_dim: int = 1024  # BGE-M3
    embedder_backend: str = "hash"  # "hash" (dev/test only, not semantic) | "sentence-transformers"
    embedder_model: str = "BAAI/bge-m3"  # or "google/embeddinggemma-2" (768-dim; needs a vector(768) migration)
    embedder_truncate_dim: int | None = None  # Matryoshka truncation (EmbeddingGemma: 512/256/128)
    embedder_max_seq_length: int = 512
    chunk_max_chars: int = 1500
    ingestion_mode: str = "celery"  # "celery" | "off"

    # Free LLM providers, tried in this order. Keys come from env only. Model names change often:
    # VERIFY each against the provider's current free-tier model list before relying on it.
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"
    groq_reasoning_effort: str = "low"  # only sent for gpt-oss models
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    openrouter_api_key: str | None = None
    openrouter_model: str = "google/gemma-4-31b-it:free"
    llm_cooldown_s: float = 60.0
    llm_first_token_timeout_s: float = 25.0

    # Chat behaviour
    chat_top_k: int = 6
    chat_history_messages: int = 6
    chat_max_tokens: int = 1024
    # Below this best cosine similarity (and no keyword hit) the tutor refuses instead of guessing.
    # UNCALIBRATED default: tune with the retrieval eval (#12) for the chosen embedding model.
    chat_min_similarity: float = 0.35


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
