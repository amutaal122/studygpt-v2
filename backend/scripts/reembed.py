"""Re-embed documents whose vectors came from a different (or unknown) model than the configured one.
Run after changing STUDYGPT_EMBEDDER_MODEL, or once after upgrading from the hash embedder:
    python -m scripts.reembed            # does the work
    python -m scripts.reembed --dry-run  # just counts
Safe to re-run: documents already on the current model are skipped."""

import argparse
import asyncio

import anyio
from sqlalchemy import select, update

from app.config import get_settings
from app.db import get_sessionmaker
from app.ingestion.embedder import get_embedder
from app.models import Chunk, Document

BATCH = 32


async def main(dry_run: bool) -> None:
    s = get_settings()
    embedder = get_embedder(s.embedder_backend, s.embedder_model, s.embedding_dim, s.embedder_truncate_dim,
                            s.embedder_max_seq_length)
    async with get_sessionmaker()() as session:
        docs = (await session.execute(select(Document.id, Document.filename).where(
            Document.status == "ready", (Document.embedder.is_(None)) | (Document.embedder != embedder.name)))).all()
        print(f"{len(docs)} document(s) to re-embed with {embedder.name}")
        if dry_run:
            return
        for doc_id, filename in docs:
            chunks = (await session.execute(select(Chunk.id, Chunk.text).where(Chunk.document_id == doc_id)
                                            .order_by(Chunk.ordinal))).all()
            for i in range(0, len(chunks), BATCH):
                part = chunks[i:i + BATCH]
                vecs = await anyio.to_thread.run_sync(embedder.embed_documents, [t for _, t in part])
                for (cid, _), v in zip(part, vecs):
                    await session.execute(update(Chunk).where(Chunk.id == cid).values(embedding=v))
            await session.execute(update(Document).where(Document.id == doc_id).values(embedder=embedder.name))
            await session.commit()  # per document: an interrupted run resumes where it stopped
            print(f"  re-embedded {filename} ({len(chunks)} chunks)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    asyncio.run(main(ap.parse_args().dry_run))
