# StudyGPT: project context

Read this before working on the code. State as of 26 December 2026.

## What it is
A study app for students only. It answers from the student's own documents with citations (and from general knowledge,
with a note, when no document is selected and theirs don't cover the question), refuses off-topic requests, and helps with exams (predicted questions, summaries, quizzes, flashcards, plans). It runs on free AI
providers or the student's own key.

## Stack
| Part | Detail |
|---|---|
| `frontend/` | Next.js 16, React 19, Tailwind 4, Vitest |
| `backend/` | FastAPI, SQLAlchemy 2 (async), Alembic (head `0029`), Python 3.14 |
| Data | PostgreSQL 17 + pgvector, Redis |
| AI | Groq, then Gemini, then OpenRouter (`app/llm/router.py`); BGE-M3 embeddings |
| Sign-in | Supabase emailed 6-digit code; tokens in HttpOnly cookies |
| Production | `deploy/` (Docker Compose + Caddy), one server |

## Where things are
| Topic | Path in `backend/app/` |
|---|---|
| Sign-in and cookies | `routers/session.py`, `cookies.py`, `auth.py`, `students.py` |
| Chat, study-only check, answer checker | `chat/` |
| Upload processing and search | `ingestion/`, `retrieval.py` |
| Summaries, predicted questions | `summary/` |
| Plan limits | `seed.py`, `entitlements.py` |
| Shared reference library | `library/` |

Frontend API calls go through `frontend/src/lib/api.ts`; sign-in state is in `lib/auth.tsx`.

## Run it on Windows
```bash
docker start studygpt-v2-db-1 studygpt-v2-redis-1
cd backend && .venv/Scripts/python.exe -m uvicorn app.main:app --port 8000
cd frontend && npm run build && npm run start -- --port 3000
```
- A Supabase project that signs with ES256 also needs `STUDYGPT_JWT_JWKS_URL` and `STUDYGPT_JWT_ISSUER` set in the
  environment when starting the backend (see `docs/AUTH.md`).
- Open the app at `localhost`, not `127.0.0.1`, or the cookies are not sent.
- `NEXT_PUBLIC_*` values are built in: rebuild after changing them.

## Test it
```bash
cd backend && .venv/Scripts/python.exe -m pytest
cd frontend && npx tsc --noEmit && npx eslint src && npx vitest run && npm run build
```
The full backend run takes about 10 minutes. The development PC has about 7 GB of RAM: run heavy jobs one at a time.

## Rules
- No secrets in code or commits. Never commit `.env` files, and check `.env.example` files before staging them.
- Do not commit `.claude/`.
- `PLAN.md` is edited by the owner only.
- Branch from `main`; open a pull request; merge only when the owner asks.
- Schema changes need a new Alembic migration.
- Prices, if ever shown, are in PKR with no dollar signs.
- Keep the study-only and students-only checks on.
- The app does not typeset LaTeX; maths is shown as plain symbols.

## State
- `main` includes work up to pull request #57.
- Pull request #58 (branch `code-sign-in`) is open with all CI checks passing: code sign-in with cookies, recent
  chats, logo, larger Free plan, maths fix.

## Open items
1. Confirm a real emailed code signs a student in. Supabase needs `{{ .Token }}` in both the "Magic Link" and
   "Confirm signup" templates and a code length of 6 (see `README.md`).
2. Replace the Groq key, which was being rejected (HTTP 401).
3. Move the secret value out of the local `backend/.env.example` into `backend/.env`.
4. Deploy: server, domain, and an email service in place of personal Gmail.
5. Planned, not started: stricter student login (re-check, device limit, admin page), learning from student
   feedback, then a fine-tuned tutor model.

## Known gaps
- Custom quiz creation and note-to-flashcards were not exercised in the last end-to-end check (bad test input);
  they have automated tests.
- Plan limits exist (Free, Student, Pro, Power) but there are no prices or payments.
