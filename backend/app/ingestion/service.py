import logging

import anyio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.chunker import chunk_blocks
from app.ingestion.embedder import Embedder
from app.ingestion.parsers import NoTextFound, UnsupportedFormat, parse_file
from app.models import Chunk, Document

log = logging.getLogger("studygpt.ingestion")
_EMBED_BATCH = 32


async def ingest_document(session: AsyncSession, document_id: str, embedder: Embedder,
                          max_chars: int = 1500) -> None:
    """parse -> chunk -> embed -> store. Idempotent: replaces any existing chunks. Never raises."""
    doc = await session.get(Document, document_id)
    if doc is None:
        log.warning("ingest: document %s not found", document_id)
        return
    doc.status, doc.error = "processing", None
    await session.commit()

    try:
        blocks = await anyio.to_thread.run_sync(parse_file, doc.storage_path, doc.extension)
        chunks = chunk_blocks(blocks, max_chars=max_chars)
        texts = [c.text for c in chunks]
        vectors: list[list[float]] = []
        for i in range(0, len(texts), _EMBED_BATCH):
            vectors.extend(await anyio.to_thread.run_sync(embedder.embed_documents, texts[i:i + _EMBED_BATCH]))

        await session.execute(delete(Chunk).where(Chunk.document_id == doc.id))
        session.add_all(
            Chunk(document_id=doc.id, ordinal=i, text=c.text, page=c.page, heading=c.heading, embedding=v)
            for i, (c, v) in enumerate(zip(chunks, vectors))
        )
        doc.status, doc.embedder = "ready", embedder.name
        await session.commit()
        log.info("ingest: document %s ready (%d chunks)", doc.id, len(chunks))
    except (UnsupportedFormat, NoTextFound) as e:
        await session.rollback()
        doc = await session.get(Document, document_id)
        doc.status, doc.error = "failed", str(e)
        await session.commit()
    except Exception:
        log.exception("ingest: document %s failed", document_id)
        await session.rollback()
        doc = await session.get(Document, document_id)
        doc.status, doc.error = "failed", "Processing failed. Please try again or contact support."
        await session.commit()
