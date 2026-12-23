"""Hybrid retrieval over a user's chunks: pgvector cosine + Postgres full-text, fused with RRF.

Postgres only (pgvector, tsvector). Everything is scoped to `user_id`; a user can never retrieve
another user's chunks.
"""

from dataclasses import dataclass, field

import anyio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.embedder import Embedder
from app.models import Chunk, Document


@dataclass
class Hit:
    chunk_id: str
    document_id: str
    filename: str
    page: int | None
    heading: str | None
    text: str
    score: float  # fused RRF score (relative ranking only)
    similarity: float | None  # cosine similarity if found by vector search; basis for "refuse if weak"
    matched_by: list[str] = field(default_factory=list)  # "vector", "fulltext"


@dataclass
class SearchResult:
    hits: list[Hit]
    top_similarity: float | None  # best cosine similarity among candidates, None if no vector candidates


def rrf_fuse(rankings: dict[str, list[str]], k: int = 60) -> dict[str, float]:
    """Reciprocal rank fusion: score(id) = sum over lists of 1 / (k + rank), rank starting at 1."""
    scores: dict[str, float] = {}
    for ids in rankings.values():
        for rank, cid in enumerate(ids, start=1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
    return scores


async def hybrid_search(
    session: AsyncSession, user_id: str, query: str, embedder: Embedder,
    document_ids: list[str] | None = None, limit: int = 8, candidates: int = 30,
) -> SearchResult:
    qvec = await anyio.to_thread.run_sync(embedder.embed_query, query)

    def scoped(stmt, vectors: bool = False):
        stmt = stmt.join(Document, Document.id == Chunk.document_id).where(
            Document.user_id == user_id, Document.status == "ready")
        if document_ids:
            stmt = stmt.where(Document.id.in_(document_ids))
        if vectors:  # vectors from a different model are not comparable: never mix them
            stmt = stmt.where(Document.embedder == embedder.name)
        return stmt

    dist = Chunk.embedding.cosine_distance(qvec).label("dist")
    vec_rows = (await session.execute(
        scoped(select(Chunk, Document.filename, dist), vectors=True).order_by(dist).limit(candidates)
    )).all()

    tsq = func.websearch_to_tsquery("simple", query)
    tsv = func.to_tsvector("simple", Chunk.text)
    fts_rows = (await session.execute(
        scoped(select(Chunk, Document.filename)).where(tsv.op("@@")(tsq))
        .order_by(func.ts_rank_cd(tsv, tsq).desc()).limit(candidates)
    )).all()

    by_id: dict[str, tuple[Chunk, str]] = {}
    sim: dict[str, float] = {}
    matched: dict[str, list[str]] = {}
    for chunk, filename, d in vec_rows:
        by_id[chunk.id] = (chunk, filename)
        sim[chunk.id] = 1.0 - float(d)
        matched.setdefault(chunk.id, []).append("vector")
    for chunk, filename in fts_rows:
        by_id.setdefault(chunk.id, (chunk, filename))
        matched.setdefault(chunk.id, []).append("fulltext")

    scores = rrf_fuse({"vector": [c.id for c, _, _ in vec_rows], "fulltext": [c.id for c, _ in fts_rows]})
    ranked = sorted(scores, key=scores.get, reverse=True)[:limit]
    hits = [
        Hit(chunk_id=cid, document_id=by_id[cid][0].document_id, filename=by_id[cid][1],
            page=by_id[cid][0].page, heading=by_id[cid][0].heading, text=by_id[cid][0].text,
            score=scores[cid], similarity=sim.get(cid), matched_by=matched[cid])
        for cid in ranked
    ]
    return SearchResult(hits=hits, top_similarity=max(sim.values()) if sim else None)
