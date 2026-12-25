import asyncio
import hashlib
import logging
import re
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from datetime import datetime, timezone

import anyio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.chunker import chunk_blocks
from app.ingestion.embedder import Embedder
from app.ingestion.parsers import Block
from app.library.sources import SOURCES, Source
from app.models import LibraryChunk, LibrarySource

log = logging.getLogger("studygpt.library")
Fetch = Callable[[Source], Awaitable[str]]
_EMBED_BATCH = 32
_HEADING = re.compile(r"^\s*(?:#{1,6}\s+(.+?)|=+\s*(.+?)\s*=+)\s*$")


def text_to_blocks(text: str) -> list[Block]:
    """Split plain text into paragraph blocks, tracking the latest heading (markdown '#' or wiki '== x ==')."""
    heading: str | None = None
    blocks: list[Block] = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        m = _HEADING.match(para) if "\n" not in para else None
        if m:
            heading = (m.group(1) or m.group(2)).strip()[:255]
            continue
        blocks.append(Block(text=para, heading=heading))
    return blocks


async def upsert_sources(session: AsyncSession, sources: tuple[Source, ...] = SOURCES) -> dict[str, LibrarySource]:
    existing = {s.slug: s for s in (await session.execute(select(LibrarySource))).scalars().all()}
    for src in sources:
        row = existing.get(src.slug)
        fields = dict(kind=src.kind, title=src.title, subject=src.subject, url=src.url, license=src.license,
                      license_url=src.license_url, attribution=src.attribution)
        if row is None:
            row = LibrarySource(slug=src.slug, status="pending", **fields)
            session.add(row)
            existing[src.slug] = row
        else:
            for k, v in fields.items():
                setattr(row, k, v)
    await session.commit()
    return existing


async def ingest_source(session: AsyncSession, row: LibrarySource, src: Source, embedder: Embedder,
                        fetch: Fetch, max_chars: int = 1500, embed_lock: asyncio.Lock | None = None) -> str:
    """Returns 'skipped' (unchanged), 'updated' or 'failed'. Never raises.

    `embed_lock` is held for one batch at a time, so an upload waits for a batch, not for the whole refresh."""
    row_id = row.id  # kept: the rollback below expires `row`
    try:
        text = await fetch(src)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if row.status == "ready" and row.content_hash == digest:
            row.fetched_at, row.error = datetime.now(timezone.utc), None
            await session.commit()
            return "skipped"
        chunks = chunk_blocks(text_to_blocks(text), max_chars=max_chars)
        if not chunks:
            raise ValueError("no text to index")
        texts = [c.text for c in chunks]
        vectors: list[list[float]] = []
        for i in range(0, len(texts), _EMBED_BATCH):
            async with embed_lock or nullcontext():
                vectors.extend(await anyio.to_thread.run_sync(embedder.embed_documents, texts[i:i + _EMBED_BATCH]))
        await session.execute(delete(LibraryChunk).where(LibraryChunk.source_id == row.id))
        session.add_all(LibraryChunk(source_id=row.id, ordinal=i, text=c.text, heading=c.heading, embedding=v)
                        for i, (c, v) in enumerate(zip(chunks, vectors)))
        row.content_hash, row.status, row.error = digest, "ready", None
        row.fetched_at = datetime.now(timezone.utc)
        await session.commit()  # chunks and status change together: readers never see a half-replaced source
        return "updated"
    except Exception as e:  # noqa: BLE001  one bad source must not stop the rest
        log.warning("library: %s failed: %s", src.slug, type(e).__name__)
        await session.rollback()
        row = await session.get(LibrarySource, row_id)
        if row is not None:
            row.error = f"{type(e).__name__}: {e}"[:500]
            if row.status != "ready":  # keep serving the previous good copy if there is one
                row.status = "failed"
            await session.commit()
        return "failed"
