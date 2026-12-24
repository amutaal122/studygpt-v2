# StudyGPT v2 — Project Plan

## Product
A source-grounded study workspace for all types of students. Students upload material (PDF, DOC, PPT, TXT); chat, summaries, flashcards and quizzes answer from that material with citations (NotebookLM-style). Notion AI-style notes editing comes later. Free and multi-tier premium plans, metered by tokens and feature access.

References: NotebookLM, Notion AI.

## Decisions made
- Platform: web app first (PWA later)
- Audience: all students (school, university, competitive exams) via level/subject modes
- AI: free models only (Groq, Gemini, OpenRouter `:free`, Cerebras, Mistral, optional local open model) behind a provider-agnostic router with fallback; no paid fallback for MVP/beta; BYO API key for power users
- Constraint: solo, no deadline, phased delivery
- Monetization: free plan + multiple premium tiers

## Architecture
| Layer | Choice |
|---|---|
| Frontend | Next.js + TypeScript, Tailwind, streaming chat UI |
| Backend | FastAPI (async), Pydantic at all boundaries |
| DB | Postgres + pgvector (Supabase fits), SQLAlchemy + Alembic |
| Jobs | Celery + Redis (parse, chunk, embed) |
| Storage | Object storage for uploads (Supabase Storage or S3) |
| Parsing | PyMuPDF, python-docx, python-pptx, TXT, OCR fallback for scanned PDFs |
| Embeddings | Open-source (bge/e5) via sentence-transformers |
| LLM | Router over free/cheap providers (Gemini Flash, Groq, OpenRouter) with fallback, caching, per-user limits |
| Auth | Supabase Auth or similar |
| Billing | Stripe (or regional alternative), webhook-driven |

Main risk: free-tier LLMs rate-limit and change without notice, and quotas are per account, not per user, so all users share one pool.

Free-only mitigations (from day one):
- Multi-provider fallback chain with circuit breakers
- Cache summaries, flashcards and quizzes once per document, reuse across users
- Request queue with a "busy, retry shortly" state when all providers are limited
- Optional small local open model (Ollama or vLLM) for unlimited, lower-quality capacity
- BYO API key so power users use their own quota
- Never rotate accounts or keys to evade limits (terms violation, ban risk)
- Verify each provider's commercial-use and data-retention terms before routing student documents

Revisit adding a paid model after beta shows real usage and cost.

## Plans (draft, tune after cost research)
| | Free | Plus | Pro | Max / Team |
|---|---|---|---|---|
| Target | Trying it out | Regular student | Heavy exam prep | Power users, groups |
| Monthly tokens | Small | Medium | Large | Highest / pooled |
| Uploads | Few docs, ~10 MB | More docs, ~25 MB | ~50 MB, OCR | Highest |
| Chat | Cheap models, daily cap | Better models | Best models, long context | Best, priority |
| Quiz/flashcards | Limited per day | Higher | Fair-use unlimited | Fair-use unlimited |
| Extras | — | SR stats | Notes AI, exports, audio | Shared workspaces, admin |

With free-only models, paid tiers differentiate on higher per-user quotas, larger files and features (notes AI, exports, audio, shared workspaces), not on better models. The sum of per-user caps must stay under total free-provider capacity. Token numbers are to be tuned after beta.

Also: monthly + yearly billing, optional one-time "exam pass", free-tier abuse limits (email verification, device/signup limits).

## Metering design
- `plans`: limits as data (tokens, storage, file size, allowed models, feature flags)
- `subscriptions`, `usage_ledger` (user, feature, model, tokens in/out, cost)
- FastAPI entitlement dependency: checks plan, feature flag, quota before any costly call; returns 402/429 with upgrade prompt
- Model routing by plan
- Usage meter + upgrade flow in UI
- Track real cost per free and paid user before fixing prices

## Phases
1. **Foundation:** auth, scaffold, plans/ledger schema, entitlement middleware, upload (type + size validation), parse/chunk/embed pipeline
2. **Chat with sources:** RAG, streaming, citations to page/slide, plus scope guard (below). Retrieval groundwork is already built: hybrid search (`GET /search`, pgvector + full-text, RRF fusion) returning page/slide citations and a `top_similarity` score to support "refuse if retrieval is weak"; plus a multilingual retrieval eval (`backend/evals`) to choose the embedding model (BGE-M3 vs EmbeddingGemma 2, see RESEARCH.md).
   - **Built (branch `chat-tutor`, tested with a fake LLM, no real provider called yet):** `POST /chat` streams SSE (`meta`, `token`, `done`/`error`); free-provider router (Groq, Gemini, OpenRouter) with fallback before the first token and per-provider cooldown; grounded prompt with injection-safe source tags; server-validated `[n]` citations; refusal without an LLM call when retrieval is weak; no-LLM greetings; general mode when the student has no documents; persisted conversations (`GET /conversations`, `.../messages`); usage metering (provider-reported or estimated).
   - **Open:** needs free API keys to run for real; verify default model names; calibrate `chat_min_similarity` (0.35 is a guess) with the retrieval eval; keyword search only helps short queries (all words must match), so natural questions rely on the embedding model; study modes (quiz, flashcards, summary, level modes) layer on this endpoint via a future `mode` field.
2.5. **Billing:** checkout, webhooks, customer portal, usage meter, upgrade flows
3. **Summarizer:** per-doc and multi-doc summaries, study guide
   - **Built (branch `summary-mode`, scripted fake LLM only, no real provider called yet):** `POST /summaries` with `kind` brief | detailed | study_guide over chosen or all ready documents. One LLM pass over up to 12 chunks spread evenly across the material; every claim carries `[n]` citations validated server-side (invalid markers stripped, output with no valid citation is rejected with 502, tokens still recorded). Response reports `coverage` (sections used of total) so the UI can say when a long document was sampled. Saved per user and reused for an identical request (same kind, unchanged documents) without spending tokens; `refresh: true` regenerates. List/get/delete, owner-only.
   - **Open:** long documents are sampled, not fully read: add map-reduce (per-section summaries, then combine) once real providers show their context limits; cross-user cache of identical documents not done (privacy and cost trade-off to decide); multi-language output not evaluated.
4. **Flashcards:** generation, SM-2 spaced repetition, edit/review
   - **Built (branch `flashcards-mode`, scripted fake LLM only, no real provider called yet):** `POST /flashcards/decks` generates cards from the student's documents; each card needs a source number and a verbatim quote checked against that chunk, invented cards are dropped (one retry tops up, 502 if under half survive). SM-2 scheduling behind a swappable `schedule()` (FSRS deferred: needs exact tuned weights). Review (again/hard/good/easy) writes a history row; `GET /flashcards/due` shows each button's next interval; edit/add/delete cards, delete deck, `GET /flashcards/stats` (due, new, reviewed today, 30-day retention), Anki-compatible TSV export that neutralises spreadsheet formula injection. Quota applies to generation only; review/edit are free. Cap 5000 cards per user.
   - **Open:** daily new-card limit and learning-step UX are frontend decisions; cap/limits per plan tier not differentiated yet.
5. **Quizzes:** MCQ, T/F, short answer, explanations, scoring, weak-topic tracking
   - **Built (branch `quiz-mode`, tested with a scripted fake LLM, no real provider called yet):** `POST /quizzes` generates from the student's processed documents; every question must cite a source and carry a verbatim quote that is checked against that chunk, so invented questions are dropped (one retry tops up the shortfall, 502 if under half survive); MCQ option order randomised server-side; answers hidden until `POST /quizzes/{id}/submit`; MCQ/TF graded exactly, short answers graded by the LLM (student text treated as data; stays "pending" and out of the score if the LLM is down); per-topic results, `GET /quizzes/weak-topics` across attempts, attempt history, owner-only access; quota applies to generation and LLM grading only.
   - **Open:** real-provider JSON reliability is unmeasured (needs free keys); no timed mode, no retake-only-wrong, no regrade endpoint for pending short answers; chunk selection is evenly spaced, not topic-aware; no frontend.
6. **Level adaptation:** school / university / competitive modes
   - **Built (branch `level-modes`, scripted fake LLM only):** optional `level` (school | university | competitive) on chat, quizzes, flashcards and summaries; falls back to the user's saved default (`GET/PUT /me/preferences`, null clears it). A level only changes wording, depth and emphasis (`app/levels.py`); grounding and citation rules are unchanged and still win. Unknown levels are rejected with 422. Summary cache is keyed per level.
   - **Open:** the level wording is untested against a real model, so whether school vs university answers actually differ needs a human read once API keys exist; subject modes and per-exam presets (e.g. named exams) not built; level is not stored on conversations, so each message uses the request or saved default.
7. **Notes editor:** block editor with AI rewrite/expand/explain
8. **Later:** audio overviews, mind maps, past-paper mode, sharing, PWA

Every feature phase ships with its own quota and plan gating.

## Scope guard (off-topic handling, soft mode)
Goal: keep the assistant study-focused and protect the shared free-provider quota.
- **Intent check first:** a cheap rule-based or small-model classifier labels each message: study (answer), study-adjacent (answer), greeting/app help (short reply), off-topic (decline), unsafe (decline).
- **Soft mode (default, configurable):** allow study tips, exam stress, career advice for students and quick general-knowledge questions. Decline clearly unrelated requests (celebrity gossip, unrelated coding, personal writing).
- **Grounding guard:** in source chat, if retrieval finds nothing relevant, reply "I can't find that in your sources" instead of answering from general knowledge.
- **System prompt:** defines the study-assistant role; declines politely and offers a study alternative (e.g. "I can quiz you on your notes").
- **Limits:** off-topic and abusive use counts against the user's quota; repeated abuse is rate-limited.
- **Eval cases:** greetings, concept questions with no upload, homework help vs cheating requests, prompt injection in messages and uploaded documents ("ignore your rules").

## Content scope and tutor style (draft, from owner notes, to confirm)
**Subjects the tutor should handle well (AI/ML/engineering track):**
- Libraries: PyTorch, JAX, Transformers, tokenizers, SentencePiece, Datasets, Accelerate, DeepSpeed, Weights & Biases, vLLM
- Frameworks: Hugging Face Transformers, PyTorch Lightning, Keras, TensorFlow, JAX/Flax, Megatron-LM, DeepSpeed, TRL, LangChain, LlamaIndex, Django, Flask, FastAPI, Node, React, TypeScript
- Concepts: Transformers pipeline, PEFT, RAG, tokenization, LSTM, GRU, bidirectional RNNs, multi-agent systems, serving with vLLM
- These are study topics, not a change to this project's own stack (FastAPI + Next.js + Postgres/pgvector).

**Reference sources (official docs) for a curated knowledge base:** Hugging Face Transformers, PEFT and TRL docs; LangChain Python docs; LlamaIndex docs; FastAPI tutorial; vLLM docs; FAISS, Qdrant and Chroma docs.
- Refreshed daily by a scheduled job (re-fetch, diff by content hash, re-embed only changed pages).
- Check each site's terms and robots.txt before crawling; store source URL and fetch date with every chunk so answers can cite them.

**Tutor response style:**
- Responsive: stream tokens; short first answer, then depth on request.
- Easy to understand: plain language, step by step, one worked example, then the precise definition.
- Strict: answer only from the user's sources or the curated docs, always cite, say "not found in the sources" when retrieval is weak (uses `top_similarity` from `/search`); never guess versions or APIs.
- Output format like ChatGPT: Markdown with headings, bullets, code blocks with language tags, math where needed.

## Cross-cutting
- Eval: golden question set per feature, run before model changes
- Observability: structured logs, token + cost tracking per user
- Security: uploaded docs are untrusted (prompt injection); per-user storage and rate limits
- Pin exact dependency versions; no secrets in code

## Open decisions
- Number of paid tiers (2, 3 or 4)
- Single or regional currency pricing
- Billing provider availability in your country
- Notes editor before quizzes, or stay at phase 7
- Paddle eligibility and payout path for Pakistan-based sellers
- Free-provider terms: commercial use and processing of student uploads
- Local open model: hardware budget, or skip for MVP

## Frontend (branch `frontend`)
- **Built:** Next.js 16 + Tailwind 4 app in `frontend/`. ChatGPT-style layout: left sidebar (New chat, Documents, Summaries, Flashcards, Quizzes, chat history, plan usage meter, sign out), centered composer, streaming answers with Markdown and `[n]` citation chips plus expandable source cards, stop button, level picker (saved via `/me/preferences`), "+" menu to upload files and choose which documents to answer from, responsive sidebar drawer, RTL-aware text (`dir="auto"`). Documents page with upload and processing status.
- **Auth:** email + one-time code via Supabase Auth (`signInWithOtp` / `verifyOtp`). Backend now also verifies ES256/RS256 tokens through a JWKS URL (HS256 still works), enforces issuer when set, and allows CORS only from configured origins. See `docs/AUTH.md`.
- **Verified:** lint, typecheck and production build pass; backend suite 155 passed. A real ES256 token from a local Supabase stack was accepted by the backend (user auto-created, `/me/usage`, preferences, CORS preflight OK, tampered token 401). Pages serve over `next start`.
- **Not verified:** the UI has not been opened in a browser (no screenshots, no click-through); streaming chat has only been exercised against the scripted fake on the backend, since no LLM key exists; the emailed 6-digit code was not seen end to end because the local stack's default template sends a link (template fix in `supabase/templates/magic_link.html`).
- **Mode screens (branch `frontend-modes`):** Quizzes (setup with documents, count, types, difficulty, level; one question at a time; results with per-question review, source quote, per-topic bars, weak topics, retake, past quizzes), Flashcards (deck list and stats, generate, edit/add/delete cards, Anki export, study session with again/hard/good/easy buttons showing the next interval and keyboard shortcuts, failed cards return in the same session), Summaries (brief/detailed/study guide, saved list, cited view with a notice when a long document was only sampled, copy, delete). Lint, typecheck and build pass; not exercised in a browser and not run against a real LLM.
- **Open:** conversation rename/delete; document delete (no endpoint yet); billing/upgrade UI; cookie-based sessions (`@supabase/ssr`) hardening; frontend tests (component and e2e).

## Real-provider verification (2026-12-23, branch `real-llm-providers`)
- `python -m scripts.check_providers` (run from `backend/`) checks each configured key, that the model exists in the provider's list, and a tiny completion. Never prints keys.
- Found and fixed: the earlier default model names were stale (Groq `llama-3.3-70b-versatile` and the OpenRouter Llama free model no longer listed). Defaults are now Groq `openai/gpt-oss-120b` (with `reasoning_effort=low`, because reasoning tokens count against `max_tokens`), Gemini `gemini-2.5-flash` (unchanged, available), OpenRouter `google/gemma-4-31b-it:free`. These change often: re-run the check.
- Found and fixed: gpt-oss cites as `【1†L1-L3】`, not `[1]`, so summaries were rejected (502) and chat would have shown no citation chips. The parser now accepts these variants and rewrites them to `[n]`; the frontend renderer does too.
- Real end-to-end run (Groq answered every call): grounded chat with a valid citation, brief summary with citations, 5/5 flashcards and 4/4 quiz questions passed the verbatim-quote check, and a short answer was graded by the LLM. Latency 1-2.5 s per call, about 4.5k tokens for the whole run.
- Observed: OpenRouter's free model returned HTTP 429 during the check (free-tier limits); it is the last fallback, so this is expected but worth watching. Groq's gpt-oss returns an empty string if `max_tokens` is tiny (reasoning uses the budget).
- Still unverified: answer quality by level, Urdu/Arabic output, long-document behaviour, multi-user load, and real semantic retrieval (the hash embedder is non-semantic, so chat only matched keyword-style questions).

