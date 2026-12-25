"""Process uploads inside the API process, one at a time, sharing the embedding model already loaded for search.

For a single server or a small machine: a separate Celery worker would hold a second copy of a 2.3 GB model.
Run one API process in this mode; with several, use ingestion_mode "celery".
"""

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.ingestion.embedder import get_embedder
from app.ingestion.ocr import Ocr
from app.ingestion.service import ingest_document
from app.models import Document

log = logging.getLogger("studygpt.ingestion")
_ATTEMPTS = 3


async def process(maker: async_sessionmaker[AsyncSession], document_id: str, s: Settings) -> None:
    """One document, start to finish. Used by the Celery task too."""
    embedder = await asyncio.to_thread(get_embedder, s.embedder_backend, s.embedder_model, s.embedding_dim,
                                       s.embedder_truncate_dim, s.embedder_max_seq_length)
    ocr = Ocr(s.ocr_languages, s.ocr_dpi, s.ocr_max_pages, s.ocr_page_timeout_s) if s.ocr_enabled else None
    async with maker() as session:
        await ingest_document(session, document_id, embedder, max_chars=s.chunk_max_chars, ocr=ocr)


class InlineIngestion:
    def __init__(self, maker: async_sessionmaker[AsyncSession], settings: Settings, retry_delay_s: float = 5.0):
        self._maker, self._settings, self._delay = maker, settings, retry_delay_s
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._task: asyncio.Task | None = None
        self.embed_lock = asyncio.Lock()  # shared with the library refresh: one heavy embedding job at a time

    def enqueue(self, document_id: str) -> None:
        self._queue.put_nowait(document_id)

    async def start(self) -> None:
        """Pick up what a restart interrupted, then wait for new uploads."""
        async with self._maker() as s:
            left = (await s.execute(select(Document.id).where(
                Document.status.in_(("pending", "processing")), Document.storage_path != "")
                .order_by(Document.created_at))).scalars().all()
        for document_id in left:
            self.enqueue(document_id)
        if left:
            log.info("ingest: resuming %d unfinished documents", len(left))
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        while True:
            document_id = await self._queue.get()
            for attempt in range(1, _ATTEMPTS + 1):
                try:
                    async with self.embed_lock:
                        await process(self._maker, document_id, self._settings)
                    break
                except Exception:  # noqa: BLE001  one document (or a dropped connection) must not end the loop
                    log.exception("ingest: document %s, attempt %d of %d", document_id, attempt, _ATTEMPTS)
                    if attempt < _ATTEMPTS:
                        await asyncio.sleep(self._delay)
