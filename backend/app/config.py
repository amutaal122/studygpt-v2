from functools import lru_cache
from typing import Literal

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
    # Sign-in by emailed code: the API asks Supabase to send and check it (app/routers/session.py). The publishable
    # key is the browser-safe one, never the secret key. cookie_secure must be true wherever the site uses HTTPS.
    supabase_url: str | None = None
    supabase_key: str | None = None
    cookie_secure: bool = False
    # Where "today" begins, in hours ahead of UTC, for streaks, goals and plans. 5 is Pakistan (no daylight saving).
    # Usage quotas are not affected (app/entitlements.py counts them in UTC).
    study_utc_offset_hours: int = Field(default=5, ge=-12, le=14)
    # Students only. When on, everyone else gets a 403 from every endpoint except data export and deletion.
    # School addresses (.edu, .edu.xx, .ac.xx) qualify; the comma-separated lists add more (see app/students.py).
    # Put your own address in student_emails BEFORE turning this on, or you lock yourself out.
    students_only: bool = False
    student_domains: str = ""  # e.g. "myschool.org,college.example"
    student_emails: str = ""   # single addresses, for students without a school mailbox
    # Browser origins allowed to call the API (the Next.js frontend).
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    upload_dir: str = "uploads"
    allowed_extensions: tuple[str, ...] = ("pdf", "doc", "docx", "ppt", "pptx", "txt")
    # Sent to Wikipedia in the User-Agent, as its robot policy asks: an email or a page about this app. It becomes
    # visible to them, so nothing is sent by default and Wikipedia sources stay off until it is set.
    library_contact: str | None = None
    # Only with ingestion_mode "inline": the API refreshes the library itself when the last refresh is over a day old.
    library_daily_refresh: bool = True
    embedding_dim: int = 1024  # BGE-M3
    embedder_backend: str = "sentence-transformers"  # "hash" is for tests only: it is not semantic
    embedder_model: str = "BAAI/bge-m3"  # or "google/embeddinggemma-2" (768-dim; needs a vector(768) migration)
    embedder_truncate_dim: int | None = None  # Matryoshka truncation (EmbeddingGemma: 512/256/128)
    embedder_max_seq_length: int = 512
    chunk_max_chars: int = 1500
    # Vector search (app/retrieval.py). Up to this many chunks in scope (one student's documents, or the library) are
    # compared one by one: perfect recall, cost grows with the scope only. Larger scopes use the HNSW index.
    vector_exact_max_chunks: int = Field(default=10_000, ge=0)
    vector_ef_search: int = Field(default=100, ge=1, le=1000)  # HNSW candidate list; never below the rows asked for
    vector_max_scan_tuples: int = Field(default=20_000, ge=1)  # where a filtered HNSW scan gives up
    # Who reads uploaded documents. celery: a separate worker. inline: this API process, one at a time (small machines,
    # one API process only). off: nobody, uploads stay pending (tests).
    ingestion_mode: Literal["celery", "inline", "off"] = "celery"

    # Free LLM providers, tried in this order. Keys come from env only. Model names change often:
    # VERIFY each against the provider's current free-tier model list before relying on it.
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"
    groq_reasoning_effort: str = "low"  # only sent for gpt-oss models
    # The study-only check runs on every message. Groq counts each model's daily limit separately, so giving it a
    # smaller model leaves the answer model's allowance for answers. Empty = use the normal chain.
    groq_gate_model: str = "openai/gpt-oss-20b"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    openrouter_api_key: str | None = None
    openrouter_model: str = "google/gemma-4-31b-it:free"
    llm_cooldown_s: float = 60.0
    # Our own fine-tuned tutor model on an OpenAI-compatible server (Ollama: http://localhost:11434/v1).
    # OFF unless both the URL and the model name are set. It only writes streamed tutor answers; the hosted
    # models above are its fallback and still run the study-only gate, the answer checker and every other feature.
    # Turn it on only after `training/eval.py` says it is no worse (training/EVAL.md).
    own_model_base_url: str | None = None
    own_model_name: str | None = None  # e.g. "studygpt-tutor"
    own_model_api_key: str | None = None  # only for servers that ask for one; Ollama does not
    # Rate limits (Redis). AI requests per user per minute apply even to students using their own key.
    rate_limit_enabled: bool = True
    ai_requests_per_minute: int = 20
    public_views_per_minute: int = 60
    library_searches_per_minute: int = 60  # each search runs the embedding model
    # Whole-API limits (middleware). A signed-in student is counted by their token, so a school sharing one
    # address does not share one limit; the per-address limit is a backstop above all of them.
    api_requests_per_minute_token: int = 300
    api_requests_per_minute_ip: int = 900
    anonymous_requests_per_minute: int = 120   # requests with no Authorization header
    write_requests_per_minute: int = 120       # POST / PUT / PATCH / DELETE per token
    uploads_per_minute: int = 20               # document uploads per token
    # Largest request body: JSON bodies, and (separately) a document upload including its form overhead.
    max_body_bytes: int = 2_000_000
    max_upload_body_bytes: int = 110 * 1024 * 1024
    # Fernet key that encrypts students' own API keys at rest. Unset = own keys are disabled.
    # Generate: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # Changing it makes stored keys unreadable: students then re-enter them.
    key_encryption_key: str | None = None
    llm_first_token_timeout_s: float = 25.0

    # OCR for scanned PDFs (needs the Tesseract program; see app/ingestion/ocr.py). Languages not installed are skipped.
    ocr_enabled: bool = True
    ocr_languages: str = "eng+urd+ara"
    ocr_dpi: int = 200
    ocr_max_pages: int = 100  # scanned pages read per document; the rest are skipped and the student is told
    ocr_page_timeout_s: float = 90.0

    # Chat behaviour
    # A separate model checks that each message is about studying before anything is answered (app/chat/study_gate.py).
    study_only: bool = True
    chat_top_k: int = 6
    chat_history_messages: int = 6
    chat_max_tokens: int = 1024
    # A second model re-reads the cited sources (app/chat/checker.py). Up to 3 extra calls per cited answer.
    chat_checker_enabled: bool = True
    chat_checker_timeout_s: float = 30.0
    # Below this best cosine similarity (and no keyword hit) the tutor refuses instead of guessing.
    # Calibrated for BGE-M3 with `python -m evals.scope_calibration` (34 answerable / 36 unanswerable questions):
    # 0.47 wrongly refuses 3% of answerable questions and wrongly lets 8% of unanswerable ones through
    # (the prompt still makes the model decline those); 0.45 lets 25% through, 0.50 refuses 9%.
    # The value is specific to the embedding model: re-run the calibration after changing it.
    chat_min_similarity: float = 0.47


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
