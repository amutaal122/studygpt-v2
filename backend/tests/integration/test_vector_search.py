"""Vector search when one student's chunks are a tiny part of the table (app/retrieval.py `nearest`)."""

import numpy as np
import pytest
from sqlalchemy import cast, event, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from pgvector.sqlalchemy import HALFVEC

from app.config import get_settings
from app.library.search import library_search
from app.models import Chunk, Document, LibraryChunk, LibrarySource, User
from app.retrieval import hybrid_search

DIM = 1024
OTHERS, MINE = 400, 12
# What pgvector 0.8 does by default, with the planner made to choose the index (as it does on a big table).
FORCE_INDEX = ("SET LOCAL enable_sort = off", "SET LOCAL enable_seqscan = off", "SET LOCAL hnsw.iterative_scan = off")


class FixedEmbedder:
    name = "fixed"

    def __init__(self, vec):
        self.vec = vec

    def embed_query(self, text):
        return self.vec


def _near(rng, centre, n, noise):
    v = centre + noise * rng.standard_normal((n, DIM)) / np.sqrt(DIM)
    return (v / np.linalg.norm(v, axis=1, keepdims=True)).tolist()


@pytest.fixture
def query_vec():
    v = np.random.default_rng(1).standard_normal(DIM)
    return (v / np.linalg.norm(v)).tolist()


@pytest.fixture
def limits(monkeypatch):
    """Change retrieval settings for one test."""
    return lambda **kw: [monkeypatch.setattr(get_settings(), k, v) for k, v in kw.items()]


async def _seed(maker, query_vec):
    """Bob owns the 400 chunks nearest to the question; Alice's 12 are relevant but further away."""
    rng, q = np.random.default_rng(2), np.array(query_vec)
    async with maker() as s:
        s.add_all([User(id="alice", plan_code="free"), User(id="bob", plan_code="free")])
        await s.flush()
        for user in ("alice", "bob"):
            s.add(Document(id=user, user_id=user, filename=f"{user}.txt", extension="txt", size_bytes=1,
                           sha256=user, storage_path="x", status="ready", embedder="fixed"))
        await s.flush()
        for user, n, noise in (("bob", OTHERS, 0.3), ("alice", MINE, 1.5)):
            await s.execute(insert(Chunk), [
                {"id": f"{user}-{i}", "document_id": user, "ordinal": i, "text": "words", "embedding": v}
                for i, v in enumerate(_near(rng, q, n, noise))])
        await s.commit()
        await s.execute(text("ANALYZE chunks"))
        await s.commit()


async def test_filtering_after_an_index_scan_loses_a_small_students_chunks(pg_sessionmaker, query_vec):
    """The bug: the index returns the nearest chunks of everybody, and the filter then removes them all."""
    await _seed(pg_sessionmaker, query_vec)
    by_index = cast(Chunk.embedding, HALFVEC(DIM)).cosine_distance(cast(query_vec, HALFVEC(DIM)))
    naive = (select(Chunk.id).join(Document, Document.id == Chunk.document_id)
             .where(Document.user_id == "alice", Document.status == "ready", Document.embedder == "fixed")
             .order_by(by_index).limit(30))
    async with pg_sessionmaker() as s:
        for stmt in FORCE_INDEX:
            await s.execute(text(stmt))
        assert (await s.execute(naive)).all() == []

        # Same transaction, same hostile settings: every one of Alice's chunks is found, and none of Bob's.
        found = await hybrid_search(s, "alice", "zzz", FixedEmbedder(query_vec), limit=20)
    assert {h.chunk_id for h in found.hits} == {f"alice-{i}" for i in range(MINE)}
    assert found.hits[0].similarity == found.top_similarity > 0.4


async def test_large_scope_uses_the_index_and_agrees_with_exact_search(pg_sessionmaker, query_vec, limits):
    await _seed(pg_sessionmaker, query_vec)
    emb = FixedEmbedder(query_vec)
    async with pg_sessionmaker() as s:
        exact = await hybrid_search(s, "bob", "zzz", emb)

    limits(vector_exact_max_chunks=0)
    sent = []
    engine = pg_sessionmaker.kw["bind"].sync_engine

    def record(conn, cursor, statement, params, context, many):
        if "ORDER BY" in statement and "halfvec" in statement.lower():
            sent.append((statement, params))

    event.listen(engine, "before_cursor_execute", record)
    try:
        async with pg_sessionmaker() as s:
            indexed = await hybrid_search(s, "bob", "zzz", emb)
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert len({h.chunk_id for h in exact.hits} & {h.chunk_id for h in indexed.hits}) >= 7  # recall@8
    # Scores come from the full vectors, so the "refuse if weak" threshold means the same on both paths.
    assert indexed.top_similarity == pytest.approx(exact.top_similarity, abs=1e-9)
    assert len(sent) == 1
    async with pg_sessionmaker() as s:  # the query and the index expression must match, or the index is dead weight
        await s.execute(text("SET LOCAL enable_sort = off"))
        plan = await (await s.connection()).exec_driver_sql("EXPLAIN " + sent[0][0], sent[0][1])
        assert "ix_chunks_embedding_hnsw" in "\n".join(r[0] for r in plan)


async def test_an_index_scan_that_gives_up_early_falls_back_to_exact(pg_sessionmaker, query_vec, limits):
    await _seed(pg_sessionmaker, query_vec)
    limits(vector_exact_max_chunks=0, vector_ef_search=1, vector_max_scan_tuples=1)
    async with pg_sessionmaker() as s:
        await s.execute(text("SET LOCAL enable_sort = off"))
        found = await hybrid_search(s, "alice", "zzz", FixedEmbedder(query_vec), limit=20)
    assert len(found.hits) == MINE


async def test_index_settings_do_not_outlive_the_transaction(pg_sessionmaker, query_vec, limits):
    await _seed(pg_sessionmaker, query_vec)
    limits(vector_exact_max_chunks=0)
    show = text("SELECT current_setting('hnsw.ef_search'), current_setting('hnsw.iterative_scan')")
    async with pg_sessionmaker.kw["bind"].connect() as conn:  # one connection, as a pool would hand it on
        await conn.execute(text("LOAD 'vector'"))
        before = (await conn.execute(show)).one()
        async with AsyncSession(bind=conn) as s:
            await hybrid_search(s, "bob", "zzz", FixedEmbedder(query_vec))
            assert (await conn.execute(show)).one()[0] == "100"
        await conn.rollback()
        assert (await conn.execute(show)).one() == before


async def test_chunks_without_a_vector_are_not_vector_hits(pg_sessionmaker, query_vec, limits):
    await _seed(pg_sessionmaker, query_vec)
    async with pg_sessionmaker() as s:
        s.add(Chunk(id="blank", document_id="alice", ordinal=99, text="zzz", embedding=None))
        await s.commit()
        for cap in (10_000, 0):
            limits(vector_exact_max_chunks=cap)
            found = await hybrid_search(s, "alice", "zzz", FixedEmbedder(query_vec), limit=20)
            blank = next(h for h in found.hits if h.chunk_id == "blank")
            assert blank.matched_by == ["fulltext"] and blank.similarity is None


async def test_library_search_finds_a_small_subject_among_many_chunks(pg_sessionmaker, query_vec):
    rng, q = np.random.default_rng(3), np.array(query_vec)
    async with pg_sessionmaker() as s:
        for subject, n, noise in (("Maths", OTHERS, 0.3), ("Biology", MINE, 1.5)):
            s.add(LibrarySource(id=subject, slug=subject, kind="markdown", title=subject, subject=subject, url="https://x",
                                license="CC BY-SA 4.0", license_url="https://y", attribution="a", status="ready"))
            await s.flush()
            await s.execute(insert(LibraryChunk), [
                {"id": f"{subject}-{i}", "source_id": subject, "ordinal": i, "text": "words", "embedding": v}
                for i, v in enumerate(_near(rng, q, n, noise))])
        await s.commit()
        for stmt in FORCE_INDEX:
            await s.execute(text(stmt))
        found = await library_search(s, "zzz", FixedEmbedder(query_vec), subject="Biology", limit=20)
    assert {h.chunk_id for h in found.hits} == {f"Biology-{i}" for i in range(MINE)}
