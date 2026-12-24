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
    upload_dir: str = "uploads"
    allowed_extensions: tuple[str, ...] = ("pdf", "doc", "docx", "ppt", "pptx", "txt")
    embedding_dim: int = 1024  # BGE-M3
    embedder_backend: str = "hash"  # "hash" (dev/test only, not semantic) | "sentence-transformers"
    embedder_model: str = "BAAI/bge-m3"  # or "google/embeddinggemma-2" (768-dim; needs a vector(768) migration)
    embedder_truncate_dim: int | None = None  # Matryoshka truncation (EmbeddingGemma: 512/256/128)
    embedder_max_seq_length: int = 512
    chunk_max_chars: int = 1500
    ingestion_mode: str = "celery"  # "celery" | "off"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
