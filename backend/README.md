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
