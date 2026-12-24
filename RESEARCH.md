# Research Brief: StudyGPT v2 (source-grounded AI study platform)
**Date:** 2026-12-22  **Overall confidence:** Medium (many figures come from third-party blogs; vendor pages were only partly fetchable. Items marked VERIFY must be checked on the vendor page before they go into PLAN.md.)

## TL;DR
- Competitors split into two groups. NotebookLM is source-grounded but has no real flashcard/spaced-repetition loop. Quizlet, Knowt and Gizmo have flashcards but weak source grounding. A source-grounded app with flashcards, quizzes and spaced repetition in one place is a real gap.
- Free LLM tiers are volatile. Gemini cut free quotas in Dec 2025 (third-party report, not confirmed by Google). OpenRouter `:free` models allow 20 RPM and only 50 req/day (1,000/day after buying 10 credits). Groq and Cerebras free limits are small. Do not build the product on one free provider. Use a provider-agnostic router with fallbacks, and plan to move to cheap paid inference (about $0.1-0.6 per 1M tokens) as soon as there is revenue.
- A free user costs about $0.01-0.05/month if you cap tokens and use a small model plus self-hosted embeddings. A paid user costs about $0.3-2/month. Margins are fine at $5-20 tier prices, provided you cap and cache.
- Stripe does not support Pakistan-based businesses. Use a merchant of record (Paddle or Lemon Squeezy, 5% + $0.50) and check country eligibility and payout method first. Payoneer is a fallback for receiving payouts.
- Embeddings: self-host BGE-M3 (multilingual, 8k context, MIT) or Qwen3-Embedding-0.6B (VERIFY). Parse with Docling (tables/layout) and use Tesseract/PaddleOCR for scans. Always store page and slide numbers with each chunk so citations can be checked.

---

## 1. Competitors

Sources are dated 2026. Pricing from aggregator blogs must be VERIFY before use.

| Product | Core | Free tier | Paid (reported) | Source grounding | Main complaints |
|---|---|---|---|---|---|
| NotebookLM (Google) | Source-grounded chat, audio overviews, notes, quiz/flashcards | 50 sources/notebook, 500k words or 200MB per source | Plus/Pro 100/300 sources; Ultra 500-600. Plus price conflicts: $4.99 vs $7.99 (VERIFY) | Strong, inline citations | Source/usage caps, no spaced repetition, no real study tracking, limited export |
| Quizlet | Flashcard library, Learn mode | Core cards free, AI features capped monthly | Plus subscription (price VERIFY) | Weak, not source-grounded | Paywalled features, ads, surprise billing (Trustpilot) |
| Knowt | Flashcards, notes, practice tests | Generous free (Learn, spaced repetition, Quizlet import) | AI tier reportedly about $24.99/mo monthly (VERIFY) | Partial | Price jump for AI features |
| Gizmo | Flashcard and quiz app with game mechanics | Free with daily caps (reports: 15 lives/day, 10 AI quizzes/day; conflicting) | Unlimited tier (price VERIFY) | Limited | Daily caps |
| StudyFetch | Spark.E tutor, lectures, flashcards, quizzes | Limited free; pricing not published clearly | Reported about $7.99/mo (unconfirmed) | Moderate | Billing practices, annual-plan complaints, single-language limit |
| Anki | Spaced repetition (FSRS), open source | Free (desktop, Android); iOS paid | n/a | None | Steep learning curve, dated UI, manual card creation |
| Notion AI | Workspace AI | Limited trial | Bundled in paid Notion plans (VERIFY) | Workspace only | Not a study tool; no flashcards or SRS |

NotebookLM limits are confirmed across several sources and Google's help pages: 50/100/300 sources per notebook, about 500k words or 200MB per source. Plus price conflicts across sources.

**Gaps to exploit**
1. Source-grounded content that turns directly into flashcards and quizzes, with FSRS spaced repetition, in one tool.
2. Each flashcard and quiz item carries a citation (page or slide) back to the source.
3. Clear, non-predatory pricing: visible usage meter, monthly billing, no surprise annual charges, easy cancel.
4. Student-specific features: exam-date planner, weak-topic tracking, slide-deck handling, Anki export (.apkg) and Quizlet import.
5. Multilingual support, including Urdu and Arabic, which StudyFetch lacks.

## 2. Free and cheap LLM APIs

Free tiers change often. Treat numbers as snapshots from Dec 2026 and read them from provider limit pages at runtime where possible.

| Provider | Free-tier facts found | Notes |
|---|---|---|
| Google Gemini API | Per-project limits (extra keys do not help). Free tier exists; docs no longer publish a fixed per-model table, so look in AI Studio. A third-party report says free Flash quota dropped from 250 to 20 RPD in Dec 2025 (unconfirmed). Paid prices reportedly double on 2027-01-01 (VERIFY). Some Gemini 2.5 models reportedly retire Oct 2026 | Free-tier data may be used to improve Google products (typical for free tier; VERIFY ToS). Do not rely on it for commercial production |
| Groq | Developer-plan base limits: gpt-oss-120b and gpt-oss-20b at 10 RPM, 100 RPD, 8K TPM, 200K TPD; qwen3.8-27b similar | Very fast, but 100 requests/day is too small for multi-user. Good for burst or fallback |
| OpenRouter | `:free` models: 20 RPM; 50 req/day, or 1,000/day after buying 10 or more credits | Cheap way to reach many models; free models are often rate-limited or removed |
| Cerebras | Free trial with $5 credits: gpt-oss-120b 5 RPM, 1M TPD; qwen-3.8-27b 300 RPM, 750K TPM (temporary) | Trial credits, not a lasting free tier |
| Mistral | Not verified in this research | VERIFY: La Plateforme free "Experiment" tier limits and commercial terms |

**Reliability risks:** quotas can be cut without notice; free models are removed; free tiers often allow provider data use and may not permit commercial use; one project-level limit means you cannot scale by adding keys.

**Recommended approach**
- Put a thin router (LiteLLM, or a small custom interface) in front of all providers. Choose a model per task: small and cheap for flashcards, summaries and quiz generation; stronger for chat with citations.
- Fallback chain: primary free model, then second provider, then a paid cheap model (the "last resort" that always works).
- On 429/5xx, retry with backoff, then fail over. Keep a circuit breaker per provider.
- Cache aggressively (Redis): summaries, flashcard sets and quizzes are deterministic per document, so generate them once per document and not once per user.
- Free-tier traffic runs on free providers. Paid-tier traffic must run on paid (SLA-bearing) endpoints. Never put paying users on a free-only path.
- Record tokens per request, per user, per feature, so caps and pricing can be tuned.

## 3. Cost per user (estimates)

These are engineering estimates. Replace them with measured numbers after the first beta. Assumed price: about $0.15 in / $0.60 out per 1M tokens (small cheap model). Self-hosted embeddings have no per-token cost.

| Action | Input tokens | Output tokens | Est. cost (cheap model) |
|---|---|---|---|
| Chat message with RAG (5-8 chunks plus history) | 3-5k | 300-600 | about $0.001 |
| Summary of a 50-page doc (map-reduce) | 30-60k | 1-2k | about $0.01 |
| Flashcard set (30 cards) | 8-15k | 2-3k | about $0.003 |
| Quiz (15 questions) | 8-15k | 2-3k | about $0.003 |

**Typical monthly user cost**
- Free user (about 30 chats, 2 summaries, 2 quiz/flashcard sets): about $0.03-0.08 on a cheap model. About $0 if routed to free tiers.
- Paid user (about 600 chats, 20 summaries, 30 sets): about $1-3. On a stronger model, 5-10x more.
- The main fixed cost is not tokens. It is hosting, OCR compute and storage.

**Suggested tiers** (tokens count input plus output; prices in USD, adjust regionally)

| Tier | Price | Monthly cap | Limits |
|---|---|---|---|
| Free | $0 | about 150k tokens | 5 docs, 20MB per file, about 30 chats/day-capped, 3 quiz/flashcard generations/month, watermark-free but basic model |
| Student | $4.99-6.99 | about 2M tokens | 30 docs, 50MB, full quizzes and flashcards, FSRS |
| Pro | $9.99-12.99 | about 6M tokens | 100 docs, 100MB, better model, OCR for scans, exports |
| Power/Team | $19.99-24.99 | about 15M tokens | Large libraries, priority queue, best model, API/export |

Anchors: NotebookLM Plus reported at $4.99-7.99; Knowt AI tier about $25 monthly. Annual discount of about 30-40%, but make cancellation obvious. Add a daily soft cap besides the monthly cap to prevent a user spending the month in one day.

## 4. RAG quality

- **Parsing:** Docling for layout and tables (good for RAG); Tesseract for clean scans, PaddleOCR for multilingual or harder scans (Apache 2.0 per one comparison). Surya is reported GPL with commercial licensing, so avoid it. Mistral OCR is a paid cloud option at about $1-1.50 per 1,000 pages if self-hosted OCR is too slow.
- **Chunking:**
  - Slides: one chunk per slide, with slide title and speaker notes; merge very short consecutive slides.
  - Textbooks: structure-aware chunks (by heading), about 300-600 tokens with 10-15% overlap; keep heading path ("Ch 4 > 4.2") as metadata.
  - Scans: OCR, then chunk by page; store a confidence score so low-quality pages can be flagged.
  - Store file ID, page or slide number, and a bounding box or character offsets in each chunk.
- **Retrieval:** hybrid search (pgvector plus Postgres full-text/BM25 via `tsvector`), fused with reciprocal rank fusion, then rerank the top 30-50 down to 6-8 with a small cross-encoder (bge-reranker-v2-m3 or similar; run on CPU or skip for the free tier).
- **Long documents:** hierarchical summaries (chunk, section, document) for whole-book questions, as plain top-k retrieval fails on "summarize the whole book".
- **Citations:** have the model answer with chunk IDs (for example `[3]`), then map IDs to page or slide on the server. Check that each cited ID was in the retrieved set. If retrieval scores are too low, say "not found in your sources" instead of answering. Show the quoted passage on click.
- **Embedding model:** BGE-M3 (multilingual, long context, MIT license) is the safe default. Qwen3-Embedding-0.6B and EmbeddingGemma are alternatives. The search did not return a current verified ranking, so run a 50-100 question test on your own documents before locking in (VERIFY on the live MTEB leaderboard). Use 1024 dimensions, or truncate to 512 if storage matters.
- **Max file sizes (suggested):** Free 20MB/150 pages; Student 50MB/500 pages; Pro 100MB/1,000 pages. Scanned-page OCR counts toward a separate monthly page quota. NotebookLM allows 200MB or 500k words, so you do not need to match it on the free tier.
- **Ingestion:** run in Celery with a status indicator, and cap concurrent OCR jobs. DOC/PPT conversion via LibreOffice headless.

## 5. Billing

| Option | Fees (reported) | Tax handling | Pakistan notes |
|---|---|---|---|
| Stripe | 2.9% + $0.30 | You handle VAT/sales tax | Pakistan not supported for new accounts as of this research (several sources) |
| Stripe Managed Payments (MoR) | Stripe fees + 3.5% | Handled | Same country limitation (VERIFY) |
| Paddle | 5% + $0.50 | Merchant of record | Little detail found. VERIFY eligibility and payout rails |
| Lemon Squeezy | 5% + $0.50, plus about 1.5% for international and about 1% payout (conflicting) | Merchant of record | Pakistani sellers reported as "Rest of World": PayPal-only payouts, 3% fee, slow cycle (single source) |
| Dodo Payments and similar MoRs | About 4-5% + fee (VERIFY) | Merchant of record | Markets itself at Pakistan-based sellers |
| Payoneer | Withdrawal fees apply | n/a | Common route to receive USD in Pakistan |
| Local gateways (JazzCash, Easypaisa, bank cards) | Varies | You handle it | Only for local customers; useful for a PKR tier |

Context: pakistan payment access (Stripe, PayPal) has been under government discussion in 2026, with no confirmed outcome found.

**Student pricing patterns:** about 40-50% off or a lower-priced "Student" tier with .edu or university email verification (SheerID, or domain check); semester plans; regional pricing (purchasing-power-adjusted); free premium trial for 7-14 days without a card.

## 6. Student pain points

Evidence is mostly second-hand (Trustpilot, blogs, summaries of Reddit); no primary Reddit threads were read. Confidence: Medium-Low.

1. **Paywalls and bait pricing:** Quizlet features moved behind a paywall; Reddit replies steer to Knowt.
2. **Billing complaints:** surprise charges, difficult cancellation, annual upfront plans (Quizlet, StudyFetch).
3. **Hallucinations and accuracy:** summaries not always accurate (Fast Company, EdSurge); users want answers tied to their own material.
4. **Limits:** file-size, source and daily usage caps (NotebookLM, Gizmo).
5. **Language limits:** StudyFetch is reported to support one language.
6. **Academic integrity worries:** concerns that AI study aids foster cheating or shallow learning; "active recall" framing helps.

---

## Recommendation
Build a source-grounded study app whose differentiator is verified citations plus an FSRS flashcard and quiz loop. Run it on a provider-agnostic LLM router (free providers for the free tier, cheap paid inference for paid users), self-hosted BGE-M3 with hybrid search, and a merchant of record for billing.

## Update: free-only LLM decision (owner decision)
The owner chose to use only free models (Groq, Gemini, OpenRouter `:free`, Cerebras, Mistral and similar) with no paid fallback, at least for MVP and early beta. Consequences:
- Free quotas are per account or key, not per user, so all users share one pool. Groq is about 100 requests/day per model and OpenRouter `:free` about 50/day, so capacity runs out after a few dozen active students.
- Terms may restrict commercial use or use data for training. Verify before routing student documents (open item).
- Quotas change without notice (Gemini reportedly cut its free quota in Dec 2025, unverified).
- Do not rotate accounts or keys to get around limits: it breaks provider terms and risks bans.
- Mitigations: multi-provider fallback chain; aggressive per-document caching; request queue with a clear "busy, retry shortly" state; optional small local open model (Llama or Qwen via Ollama or vLLM) for unlimited but lower-quality capacity; bring-your-own-key (BYO key) so power users spend their own quota.
- Plan impact: premium tiers cannot promise much better models or large token pools. They sell higher per-user quotas, larger files and extra features (notes AI, exports, audio, shared workspaces), and the sum of per-user caps must stay under total free-provider capacity. Revisit a paid model once beta shows real usage and cost.

## Update: EmbeddingGemma 2 vs BGE-M3 (embedding model choice)
Source: https://huggingface.co/google/embeddinggemma-2 and the 300m model page (fetched 2026-12-22, secondary summary; re-check the pages before relying on any number).

| | BGE-M3 (current default) | EmbeddingGemma 2 | EmbeddingGemma 300m |
|---|---|---|---|
| Size | ~568M, text | 740M total (270M text + vision 170M + audio 300M), multimodal | 300M, text |
| Dim | 1024 | 768, Matryoshka 512/256/128 | 768, Matryoshka 512/256/128 |
| Max tokens | 8192 | 8192 | 2048 |
| Languages | 100+ incl. Urdu/Arabic (widely used) | "100+", Urdu/Arabic **not named**, no per-language scores | "100+", not named |
| MTEB multilingual v2 | not re-measured here | 61.36 (768d), 60.41 (256d), 57.89 (128d) | 61.15 |
| License / access | MIT | header says Apache-2.0 but the license link text points at a "gemma_4_license" URL; **gating unconfirmed** | Gemma license, gated |
| Prefixes | none | asymmetric: `task: search result \| query: ` and `title: none \| text: ` | same |
| Precision | any | bfloat16 or float32 only, **not float16** | same |

Findings:
- EmbeddingGemma 2's text-only multilingual score is barely above its predecessor (61.36 vs 61.15); the large gain is code retrieval (78.68 vs 68.76) and multimodality. For text study material, the case for it over BGE-M3 is not proven.
- Urdu and Arabic are core to this product and neither EmbeddingGemma page claims them. Do not switch until the multilingual retrieval eval (`backend/evals`) shows it matches BGE-M3 on Urdu and Arabic queries.
- Switching changes the vector column from 1024 to 768 (or a Matryoshka size), needing a migration and re-embedding. The code supports both models; only the database column fixes the dimension.
- Matryoshka 256d keeps most of the quality (60.41 vs 61.36) at a third of the storage, relevant for the free tier's cost.
- Unverified: whether loading the multimodal checkpoint through sentence-transformers also loads the vision and audio encoders (memory), the true license terms, and whether a Hugging Face token is required.
- The retrieval eval set (15 queries) is a smoke test: a non-semantic hash baseline already scores R@1 0.73. Grow it (issue #12) before drawing conclusions from small differences.

## Decisions this research implies for PLAN.md
1. **LLM layer (superseded by the free-only update above):** LiteLLM or custom router with per-task model mapping, fallback chain and circuit breakers across free providers only, no paid last resort for now. No single-provider dependency.
2. **Caching:** generate summaries, flashcards and quizzes once per document (keyed by doc hash and settings) and share across users where permitted.
3. **Token metering:** table of usage per user, feature and model; enforce monthly and daily caps in middleware; show a usage meter in the UI.
4. **Tiers:** Free ($0, about 150k tokens/month), Student ($4.99-6.99), Pro ($9.99-12.99), Power ($19.99-24.99); numbers to be tuned after beta measurements. Monthly billing first, annual later.
5. **Billing:** start with Paddle or Lemon Squeezy (confirm Pakistan eligibility and payout path before building); keep a billing abstraction so Stripe Managed Payments or another MoR can be swapped in; consider Payoneer for payouts and a local PKR option later.
6. **Ingestion:** Docling plus Tesseract/PaddleOCR; per-slide chunking for PPT; heading-aware chunks for books; store page, slide and offsets with every chunk.
7. **Retrieval:** pgvector plus Postgres full-text, RRF fusion, optional cross-encoder rerank; BGE-M3 embeddings (validate on a 50-100 question test set).
8. **Citations:** chunk-ID citations validated server-side; refuse when retrieval confidence is low; show source quote on click.
9. **File limits:** Free 20MB, Student 50MB, Pro 100MB; separate OCR page quota.
10. **Features to ship in v1:** chat with citations, summary, flashcards with FSRS, quizzes, Anki export. Defer audio overviews and collaboration.
11. **Eval (project rule 5):** build a golden set of 50-100 questions across slides, scanned PDFs and a textbook; measure citation accuracy and refusal behaviour before launch.
12. **Trust and pricing UX:** transparent limits, easy cancellation, no annual-first upsell, 7-day trial without a card.
13. **Legal:** check each free provider's terms for commercial use and data retention before routing user documents through it; add a privacy notice.

## Open Questions
- Does Paddle accept Pakistan-based sellers, and what payout path applies? (check Paddle seller eligibility directly)
- Current Gemini and Mistral free-tier limits and commercial terms (AI Studio, Mistral console).
- Real prices for Quizlet Plus, StudyFetch, Gizmo, Knowt; confirm NotebookLM Plus price.
- Embedding model selection on own data; GPU or CPU hosting budget for OCR and embeddings.
- Whether free-provider terms allow processing student-uploaded documents.

## Sources
- [NotebookLM upgrade help](https://support.google.com/notebooklm/answer/16213268) — official tier info
- [NotebookLM work/school limits](https://support.google.com/notebooklm/answer/16337734) — official 50/100/300 source caps
- [NotebookLM Free vs Plus (freeacademy)](https://freeacademy.ai/blog/notebooklm-free-vs-plus-2026) — price conflict ($4.99)
- [NotebookLM Free vs Plus (elephas)](https://elephas.app/blog/notebooklm-free-vs-plus.md) — price conflict ($7.99)
- [Quizgecko Quizlet alternatives](https://quizgecko.com/blog/best-quizlet-alternatives) — competitor free tiers (vendor-biased)
- [Gizmo pricing (frontdeskreview)](https://frontdeskreview.com/software/ai-study-tools/gizmo/) — Gizmo caps
- [AI study tools free plans (aiera)](https://aiera.blog/best-ai-study-tools-for-students/) — comparison
- [Gemini API rate limits (official)](https://ai.google.dev/gemini-api/docs/rate-limits) — official, no fixed table
- [Gemini rate limits 2026 (activepieces)](https://www.activepieces.com/blog/gemini-api-rate-limits-for-every-tier-in-2026.md) — Dec 2025 cut claim
- [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits) — 20 RPM, 50/1000 per day
- [Groq rate limits](https://console.groq.com/docs/rate-limits) — Developer-plan limits
- [Cerebras rate limits](https://inference-docs.cerebras.ai/support/rate-limits) — free trial limits
- [Stripe vs Paddle vs Lemon Squeezy fees](https://dev.to/jettfu/stripe-vs-paddle-vs-lemon-squeezy-fee-comparison-2026-2c77) — fee comparison
- [Paddle vs Lemon Squeezy (Dodo)](https://dodopayments.com/blogs/paddle-vs-lemon-squeezy/) — 5% + 50c (vendor-biased)
- [Selling software from Pakistan (Dodo)](https://dodopayments.com/blogs/sell-software-from-pakistan) — Pakistan options (vendor-biased)
- [Payment gateways in Pakistan (Payoneer)](https://www.payoneer.com/resources/business/guide-to-payment-gateways-in-pakistan/) — Payoneer route (vendor-biased)
- [Arab News: freelancers lack PayPal/Stripe](https://www.arabnews.pk/node/2623262/pakistan) — Pakistan context
- [Best OCR models 2026 (LlamaIndex)](https://www.llamaindex.ai/agents/best-ocr-models-in-2026-accuracy-speed-and-cost-compared.md) — OCR comparison (vendor-biased)
- [Best open source OCR (Unstract)](https://unstract.com/blog/best-opensource-ocr-tools/) — OCR licensing
- [MMTEB paper](https://arxiv.org/html/2502.13595v4) — embedding benchmark background
- [Is StudyFetch worth it (tl;dv)](https://tldv.io/blog/studyfetch-review/) — billing complaints
- [StudyFetch Trustpilot](https://ca.trustpilot.com/review/studyfetch.com?page=6) — user reviews
- [Quizlet Trustpilot](https://ca.trustpilot.com/review/www.quizlet.com?page=4) — paywall complaints
- [Fast Company: AI study aids](https://www.fastcompany.com/91224589/are-ai-study-aids-cheating) — hallucination and integrity concerns
- [EdSurge: AI study tools](https://edsurge.com/news/2024-11-08-new-ai-tools-are-promoted-as-study-aids-for-students-are-they-doing-more-harm-than-good) — 2024 concerns

Hand off to: architect
