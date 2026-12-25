"""Refresh the shared library once a day inside the API process (ingestion_mode "inline"), sharing its loaded model.

The computer is often off at any given hour, so this goes by the age of the last refresh, not by the clock.
With ingestion_mode "celery", beat does this instead (app/tasks.py).
"""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.ingestion.embedder import get_embedder
from app.library.connectors import fetch_source
from app.library.ingest import Fetch
from app.library.refresh import refresh_all
from app.library.sources import SOURCES, Source
from app.models import LibrarySource

log = logging.getLogger("studygpt.library")
MAX_AGE = timedelta(hours=24)


def enabled(s: Settings) -> bool:
    """Never with the hash embedder: it is for tests, which must not reach the network."""
    return s.ingestion_mode == "inline" and s.library_daily_refresh and s.embedder_backend != "hash"


async def is_due(session: AsyncSession, sources: tuple[Source, ...] = SOURCES) -> bool:
    """A run leaves every source with a new fetched_at or an error. So a source with neither was missed (new, or the
    run was cut short), while one with an error had its turn and waits for the next daily run. If nothing at all was
    fetched in the last day (for example, no internet), a run is due whatever the errors say."""
    rows = {r.slug: r for r in (await session.execute(
        select(LibrarySource.slug, LibrarySource.fetched_at, LibrarySource.error))).all()}
    cutoff = datetime.now(timezone.utc) - MAX_AGE
    fresh = {slug for slug, r in rows.items() if r.fetched_at and r.fetched_at > cutoff}
    tried = {slug for slug, r in rows.items() if r.error}
    wanted = {src.slug for src in sources}
    return bool(wanted) and (not wanted & fresh or bool(wanted - fresh - tried))


class DailyRefresh:
    def __init__(self, maker: async_sessionmaker[AsyncSession], settings: Settings, embed_lock: asyncio.Lock | None = None,
                 *, fetch: Fetch = fetch_source, sources: tuple[Source, ...] = SOURCES,
                 start_delay_s: float = 60.0, check_every_s: float = 1800.0):
        self._maker, self._settings, self._lock = maker, settings, embed_lock
        self._fetch, self._sources = fetch, sources
        self._start_delay, self._check_every = start_delay_s, check_every_s
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def _loop(self) -> None:
        await asyncio.sleep(self._start_delay)  # let the API and any waiting uploads go first
        while True:
            try:
                await self._refresh_if_due()
            except Exception:  # noqa: BLE001  a dropped connection must not end the loop: the next check tries again
                log.exception("library: daily refresh failed")
            await asyncio.sleep(self._check_every)

    async def _refresh_if_due(self) -> None:
        async with self._maker() as session:
            if not await is_due(session, self._sources):
                return
        s = self._settings
        embedder = await asyncio.to_thread(get_embedder, s.embedder_backend, s.embedder_model, s.embedding_dim,
                                           s.embedder_truncate_dim, s.embedder_max_seq_length)
        async with self._maker() as session:
            await refresh_all(session, embedder, self._fetch, self._sources, s.chunk_max_chars, self._lock)
