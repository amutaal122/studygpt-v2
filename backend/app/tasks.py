import asyncio

from celery import Celery
from celery.schedules import crontab
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.ingestion.embedder import get_embedder
from app.ingestion.ocr import Ocr
from app.ingestion.service import ingest_document
from app.library.refresh import run_refresh

_settings = get_settings()
celery_app = Celery("studygpt", broker=_settings.redis_url, backend=_settings.redis_url)
celery_app.conf.task_acks_late = True
celery_app.conf.worker_prefetch_multiplier = 1
celery_app.conf.task_routes = {"refresh_library": {"queue": "library"}}  # its own worker, see docker-compose.yml
celery_app.conf.beat_schedule = {
    # A clock time, not "every 24 hours": an interval restarts with beat, so frequent restarts could skip it forever.
    "refresh-library-daily": {"task": "refresh_library", "schedule": crontab(hour=2, minute=0)},  # UTC
}


async def _run(document_id: str) -> None:
    s = get_settings()
    engine = create_async_engine(s.database_url, pool_pre_ping=True)  # fresh engine: new event loop per task
    try:
        embedder = get_embedder(s.embedder_backend, s.embedder_model, s.embedding_dim,
                                s.embedder_truncate_dim, s.embedder_max_seq_length)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            ocr = Ocr(s.ocr_languages, s.ocr_dpi, s.ocr_max_pages, s.ocr_page_timeout_s) if s.ocr_enabled else None
            await ingest_document(session, document_id, embedder, max_chars=s.chunk_max_chars, ocr=ocr)
    finally:
        await engine.dispose()


@celery_app.task(name="ingest_document", autoretry_for=(ConnectionError,), retry_backoff=True, max_retries=3)
def ingest_document_task(document_id: str) -> None:
    asyncio.run(_run(document_id))


def enqueue_ingestion(document_id: str) -> None:
    ingest_document_task.delay(document_id)


@celery_app.task(name="refresh_library", autoretry_for=(ConnectionError,), retry_backoff=True, max_retries=2)
def refresh_library_task() -> dict:
    return asyncio.run(run_refresh())
