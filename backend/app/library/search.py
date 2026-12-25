"""Hybrid search over the shared open-licensed library (pgvector cosine + full-text, fused with RRF).

Library content is shared by every student and is never tied to a user. It lives in its own tables, so a
student's private documents can never appear here.
"""

from dataclasses import dataclass

import anyio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.embedder import Embedder
from app.models import LibraryChunk, LibrarySource
from app.retrieval import Hit, SearchResult, rrf_fuse


@dataclass
class LibraryHit(Hit):
    source_slug: str = ""
    title: str = ""
    url: str = ""
    license: str = ""
    attribution: str = ""


async def library_search(
    session: AsyncSession, query: str, embedder: Embedder, *, subject: str | None = None,
    limit: int = 8, candidates: int = 30,
) -> SearchResult:
    qvec = await anyio.to_thread.run_sync(embedder.embed_query, query)

    def scoped(stmt):
        stmt = stmt.join(LibrarySource, LibrarySource.id == LibraryChunk.source_id).where(
            LibrarySource.status == "ready")
        if subject:
            stmt = stmt.where(LibrarySource.subject == subject)
        return stmt

    dist = LibraryChunk.embedding.cosine_distance(qvec).label("dist")
    vec_rows = (await session.execute(
        scoped(select(LibraryChunk, LibrarySource, dist)).where(LibraryChunk.embedding.is_not(None))
        .order_by(dist).limit(candidates)
    )).all()

    tsq = func.websearch_to_tsquery("simple", query)
    tsv = func.to_tsvector("simple", LibraryChunk.text)
    fts_rows = (await session.execute(
        scoped(select(LibraryChunk, LibrarySource)).where(tsv.op("@@")(tsq))
        .order_by(func.ts_rank_cd(tsv, tsq).desc()).limit(candidates)
    )).all()

    by_id: dict[str, tuple[LibraryChunk, LibrarySource]] = {}
    sim: dict[str, float] = {}
    matched: dict[str, list[str]] = {}
    for chunk, src, d in vec_rows:
        by_id[chunk.id] = (chunk, src)
        sim[chunk.id] = 1.0 - float(d)
        matched.setdefault(chunk.id, []).append("vector")
    for chunk, src in fts_rows:
        by_id.setdefault(chunk.id, (chunk, src))
        matched.setdefault(chunk.id, []).append("fulltext")

    scores = rrf_fuse({"vector": [c.id for c, _, _ in vec_rows], "fulltext": [c.id for c, _ in fts_rows]})
    ranked = sorted(scores, key=scores.get, reverse=True)[:limit]
    hits = [
        LibraryHit(chunk_id=cid, document_id=by_id[cid][1].id, filename=by_id[cid][1].title, page=None,
                   heading=by_id[cid][0].heading, text=by_id[cid][0].text, score=scores[cid],
                   similarity=sim.get(cid), matched_by=matched[cid], source_slug=by_id[cid][1].slug,
                   title=by_id[cid][1].title, url=by_id[cid][1].url, license=by_id[cid][1].license,
                   attribution=by_id[cid][1].attribution)
        for cid in ranked
    ]
    return SearchResult(hits=hits, top_similarity=max(sim.values()) if sim else None)
