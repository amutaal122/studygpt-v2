import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.ingestion.embedder import Embedder, get_embedder
from app.library.connectors import fetch_source
from app.library.ingest import Fetch, ingest_source, upsert_sources
from app.library.sources import SOURCES, Source
from app.models import LibrarySource

log = logging.getLogger("studygpt.library")


async def refresh_all(session: AsyncSession, embedder: Embedder, fetch: Fetch = fetch_source,
                      sources: tuple[Source, ...] = SOURCES, max_chars: int = 1500,
                      embed_lock: asyncio.Lock | None = None) -> dict[str, int]:
    rows = await upsert_sources(session, sources)
    ids = {slug: row.id for slug, row in rows.items()}  # one failure rolls back and expires every loaded row
    counts = {"updated": 0, "skipped": 0, "failed": 0}
    for src in sources:
        row = await session.get(LibrarySource, ids[src.slug])
        counts[await ingest_source(session, row, src, embedder, fetch, max_chars, embed_lock)] += 1
    log.info("library refresh: %s", counts)
    return counts


async def run_refresh() -> dict[str, int]:
    s = get_settings()
    engine = create_async_engine(s.database_url, pool_pre_ping=True)
    try:
        embedder = get_embedder(s.embedder_backend, s.embedder_model, s.embedding_dim,
                                s.embedder_truncate_dim, s.embedder_max_seq_length)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            return await refresh_all(session, embedder, max_chars=s.chunk_max_chars)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(asyncio.run(run_refresh()))
