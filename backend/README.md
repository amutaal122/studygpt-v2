# StudyGPT v2 backend

```bash
docker compose up -d db redis          # from repo root: Postgres+pgvector, Redis
python -m venv .venv && .venv\Scripts\pip install -r requirements-dev.txt
cp .env.example .env                   # set STUDYGPT_JWT_SECRET
alembic upgrade head                   # create schema
uvicorn app.main:app --reload          # API
celery -A app.tasks worker --pool=solo -l info   # ingestion worker (solo pool on Windows)
                                       # low on memory? STUDYGPT_INGESTION_MODE=inline needs no worker
docker compose --profile library up -d --build   # from repo root: refreshes the shared library daily at 02:00 UTC
python -m app.library.refresh          # or refresh it once, now
pytest                                 # unit + integration (integration auto-skips without Postgres/Redis)
```

## Daily library refresh

With `STUDYGPT_INGESTION_MODE=inline` the API refreshes the shared library itself, so the `library` profile above is not
needed. It checks a minute after startup and then every 30 minutes, and refreshes when the last one is over 24 hours
old, so it catches up after the computer was off. A source that fails keeps its previous copy and is tried again in the
next daily refresh. Turn it off with `STUDYGPT_LIBRARY_DAILY_REFRESH=false`.

## Study questions only

Before chat answers, a separate model sorts the message into study, off-topic or needs help (`app/chat/study_gate.py`).
Off-topic messages get a fixed reply and no answer model is called; if the check fails, nothing is answered. Ten
off-topic messages in a day pause chat for 30 minutes. A call for help always gets the help reply. The notes assistant
is checked too when it would write something new. `STUDYGPT_STUDY_ONLY=false` turns it off.
Measure it with `python -m evals.study_eval` (uses the LLM quota).

## Students only

Set `STUDYGPT_STUDENTS_ONLY=true` to let in only school addresses (`.edu`, `.edu.xx`, `.ac.xx`) plus the
comma-separated `STUDYGPT_STUDENT_DOMAINS` and `STUDYGPT_STUDENT_EMAILS`. Add your own address first. An address
proves access to a school mailbox, not enrolment.

## Answer checker

A second model re-reads the cited sources after each cited answer (`STUDYGPT_CHAT_CHECKER_ENABLED`, on by default) and
costs one to three extra calls. Re-run `python -m evals.checker_eval` after changing a model or a prompt.

Integration tests use a throwaway `studygpt_test` database, never the dev one.

## OCR for scanned PDFs (optional)

Scanned PDFs (no selectable text) are read with [Tesseract](https://github.com/tesseract-ocr/tesseract), which must be
installed on the machine running the ingestion worker, with the language packs you want:

```bash
sudo apt-get install tesseract-ocr tesseract-ocr-eng tesseract-ocr-urd tesseract-ocr-ara   # Debian/Ubuntu
# Windows: the UB-Mannheim installer, choosing Urdu and Arabic under "Additional language data"
```

Settings (`STUDYGPT_` prefix): `OCR_ENABLED`, `OCR_LANGUAGES` (default `eng+urd+ara`; packs that are not installed
are skipped), `OCR_DPI`, `OCR_MAX_PAGES` (default 100 scanned pages per document; the rest are skipped and the
document gets a note), `OCR_PAGE_TIMEOUT_S`. Without Tesseract, a scanned PDF fails with a clear message.
