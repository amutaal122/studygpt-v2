# StudyGPT v2 backend

```bash
docker compose up -d db redis          # from repo root: Postgres+pgvector, Redis
python -m venv .venv && .venv\Scripts\pip install -r requirements-dev.txt
cp .env.example .env                   # set STUDYGPT_JWT_SECRET
alembic upgrade head                   # create schema
uvicorn app.main:app --reload          # API
celery -A app.tasks worker --pool=solo -l info   # ingestion worker (solo pool on Windows)
pytest                                 # unit + integration (integration auto-skips without Postgres/Redis)
```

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
