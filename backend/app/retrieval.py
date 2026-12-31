"""Hybrid retrieval over a user's chunks: pgvector cosine + Postgres full-text, fused with RRF.

Postgres only (pgvector, tsvector). Everything is scoped to `user_id`; a user can never retrieve
another user's chunks.
"""

from dataclasses import dataclass, field

import anyio
from pgvector.sqlalchemy import HALFVEC
from sqlalchemy import cast, func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.config import get_settings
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


async def nearest(session: AsyncSession, scoped, columns: tuple, embedding, qvec: list[float], limit: int) -> list:
    """The `limit` rows nearest to `qvec` (cosine) among those `scoped` keeps, as (*columns, distance), nearest first.

    An HNSW index covers everybody's rows and filters afterwards, so a scope that is a small part of the table can
    come back short or empty. A small scope is therefore compared exactly; only a large one uses the index.
    """
    s = get_settings()
    cap = s.vector_exact_max_chunks
    in_scope = scoped(select(literal_column("1")).select_from(embedding.class_)).limit(cap + 1).subquery()
    exact = (await session.execute(select(func.count()).select_from(in_scope))).scalar_one() <= cap

    def rows_with(distance):  # the vectors themselves are not needed, and are slow to send and parse
        return scoped(select(*columns, distance.label("dist"))).where(embedding.is_not(None)).options(defer(embedding))

    dist = embedding.cosine_distance(qvec)
    if not exact:
        # Transaction-local (the `true`), so a pooled connection goes back unchanged. strict_order keeps scanning
        # until enough rows pass the filter; it is the default in pgvector 1.0 but off in 0.8.
        await session.execute(select(
            func.set_config("hnsw.iterative_scan", "strict_order", True),
            func.set_config("hnsw.ef_search", str(min(1000, max(s.vector_ef_search, limit))), True),
            func.set_config("hnsw.max_scan_tuples", str(s.vector_max_scan_tuples), True)))
        half = HALFVEC(embedding.type.dim)
        by_index = cast(embedding, half).cosine_distance(cast(qvec, half))
        rows = (await session.execute(rows_with(dist).order_by(by_index).limit(limit))).all()
        if len(rows) == limit:
            return sorted(rows, key=lambda r: r.dist)  # the index orders by half-precision distance
        # The scan gave up early (max_scan_tuples or its memory limit): fall through to the exact answer.

    # "+ 0" makes the ordering an expression no index can serve, whatever the planner estimates.
    return list((await session.execute(
        rows_with(dist + literal_column("0")).order_by(literal_column("dist")).limit(limit))).all())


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

    vec_rows = await nearest(session, lambda stmt: scoped(stmt, vectors=True), (Chunk, Document.filename),
                             Chunk.embedding, qvec, candidates)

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
