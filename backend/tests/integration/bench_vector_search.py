"""Recall, latency and index size of vector search before (migration 0029) and after (0030). Not collected by pytest.

    STUDYGPT_TEST_DB=studygpt_test_bench python -m tests.integration.bench_vector_search

About 13,000 synthetic, clustered, normalised vectors in a throwaway database, dropped at the end. "Before" is the old
query, both as the planner runs it and with the HNSW plan it can switch to as tables grow (sorting made unattractive).
"""

import os

os.environ.setdefault("STUDYGPT_TEST_DB", "studygpt_test_bench")

import asyncio
import statistics
import time

import numpy as np
from pgvector.asyncpg import register_vector
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import tests.conftest  # noqa: F401  (test settings)
from app.config import get_settings
from app.models import Chunk, Document, LibraryChunk, LibrarySource
from app.retrieval import nearest
from tests.integration.conftest import ADMIN_DSN, TEST_DB, TEST_URL, _connect, _recreate_db, alembic

DIM, TOPICS, QUERIES = 1024, 40, int(os.environ.get("BENCH_QUERIES", "8"))  # 40 for steadier numbers
STUDENTS = {**{f"s{i}": 40 for i in range(100)}, "tiny": 20, "heavy": 5000}
DOCS = {"heavy": 25}
LIBRARY = 4000
rng = np.random.default_rng(7)
centres = rng.standard_normal((TOPICS, DIM)) / np.sqrt(DIM)
INDEXES = {"chunks": "ix_chunks_embedding_hnsw", "library_chunks": "ix_library_chunks_embedding_hnsw"}


def migrate(revision):
    for _ in range(4):  # low memory on Windows drops new connections, see conftest._connect
        result = alembic("upgrade", revision)
        if "ConnectionResetError" not in result.stderr:
            break
    assert result.returncode == 0, result.stderr


def near(topics, r=rng):
    v = centres[topics] + r.standard_normal((len(topics), DIM)) / np.sqrt(DIM)
    return (v / np.linalg.norm(v, axis=1, keepdims=True)).astype(np.float32)


async def load(c) -> dict:
    topics = {u: rng.integers(0, TOPICS, 3) for u in STUDENTS}
    for name in INDEXES.values():
        await c.execute(f"DROP INDEX {name}")
    await c.execute("INSERT INTO plans (code,name,monthly_token_cap,daily_request_cap,max_file_mb,max_documents,features)"
                    " VALUES ('free','f',1,1,1,1,'[]')")
    for u, n in STUDENTS.items():
        d = DOCS.get(u, 1)
        await c.execute("INSERT INTO users (id,plan_code,created_at) VALUES ($1,'free',now())", u)
        await c.executemany(
            "INSERT INTO documents (id,user_id,filename,extension,size_bytes,sha256,storage_path,status,embedder,created_at)"
            " VALUES ($1,$2,'f','txt',1,$1,'x','ready','bench',now())", [(f"{u}-{k}", u) for k in range(d)])
        for lo in range(0, n, 500):
            ids = range(lo, min(n, lo + 500))
            vecs = near(topics[u][[i % 3 for i in ids]])
            await c.copy_records_to_table("chunks", columns=["id", "document_id", "ordinal", "text", "embedding"],
                                          records=[(f"{u}-{i}", f"{u}-{i % d}", i, "words", v) for i, v in zip(ids, vecs)])
    for t in range(TOPICS):
        await c.execute(
            "INSERT INTO library_sources (id,slug,kind,title,subject,url,license,license_url,attribution,status,created_at)"
            " VALUES ($1,$1,'markdown','t',$2,'u','l','u','a','ready',now())", f"src{t}", f"subject{t % 8}")
        n = LIBRARY // TOPICS
        await c.copy_records_to_table("library_chunks", columns=["id", "source_id", "ordinal", "text", "embedding"],
                                      records=[(f"l{t}-{i}", f"src{t}", i, "words", v)
                                               for i, v in enumerate(near(np.full(n, t)))])
    for table, name in INDEXES.items():
        await c.execute(f"CREATE INDEX {name} ON {table} USING hnsw (embedding vector_cosine_ops)")
    await c.execute("VACUUM ANALYZE")
    return topics


async def sizes(c, label):
    for table, name in INDEXES.items():
        print(f"{label:7} {name:34} {await c.fetchval('SELECT pg_relation_size($1::regclass)', name) / 2**20:6.1f} MB")


def student_scope(user):
    return lambda stmt: stmt.join(Document, Document.id == Chunk.document_id).where(
        Document.user_id == user, Document.status == "ready", Document.embedder == "bench")


def library_scope(subject):
    def scoped(stmt):
        stmt = stmt.join(LibrarySource, LibrarySource.id == LibraryChunk.source_id).where(LibrarySource.status == "ready")
        return stmt.where(LibrarySource.subject == subject) if subject else stmt
    return scoped


async def old(session, scoped, columns, embedding, qvec, limit):
    dist = embedding.cosine_distance(qvec).label("dist")
    return (await session.execute(scoped(select(*columns, dist)).where(embedding.is_not(None))
                                  .order_by(dist).limit(limit))).all()


async def measure(conn, topics, label, search, setup=()):
    for case in ("student 40", "student 20", "student 5000", "library all", "library subject"):
        r, recall, rows, ms = np.random.default_rng(3), [], [], []
        for i in range(QUERIES + 3):  # the first three only warm the caches
            who = {"student 40": f"s{i}", "student 20": "tiny", "student 5000": "heavy"}.get(case)
            if who:
                model, columns, scoped = Chunk, (Chunk, Document.filename), student_scope(who)
                topic = r.choice(topics[who])  # a question about something the student has notes on
            else:
                model, columns, topic = LibraryChunk, (LibraryChunk, LibrarySource), int(r.integers(0, TOPICS))
                scoped = library_scope(f"subject{topic % 8}" if case == "library subject" else None)
            q = near(np.array([topic]), r)[0].tolist()
            exact = (model.embedding.cosine_distance(q) + text("0")).label("d")
            async with AsyncSession(conn) as s:
                truth = (await s.execute(scoped(select(model.id, exact)).order_by(text("d")).limit(8))).scalars().all()
                await s.rollback()
            async with AsyncSession(conn) as s:
                for stmt in setup:
                    await s.execute(text(stmt))
                t = time.perf_counter()
                got = await search(s, scoped, columns, model.embedding, q, 30)
                took = (time.perf_counter() - t) * 1000
                ids = [x[0].id for x in got]
                await s.rollback()
            if i >= 3:
                recall.append(len(set(ids[:8]) & set(truth)) / 8), rows.append(len(ids)), ms.append(took)
        print(f"{label:28} {case:16} recall@8 {np.mean(recall):.3f} (worst {min(recall):.2f})  rows>={min(rows):2}"
              f"  median {statistics.median(ms):6.1f} ms  p95 {np.percentile(ms, 95):6.1f} ms", flush=True)


async def main():
    await _recreate_db()
    try:
        migrate("0029")
        c = await _connect(TEST_URL.replace("+asyncpg", ""))
        await register_vector(c)
        t = time.time()
        topics = await load(c)
        print(f"loaded {sum(STUDENTS.values())} + {LIBRARY} rows in {time.time() - t:.0f} s", flush=True)
        # Custom plans: otherwise a statement prepared under one setting is reused under the next.
        engine = create_async_engine(TEST_URL, async_creator=lambda: _connect(
            TEST_URL.replace("+asyncpg", ""), server_settings={"plan_cache_mode": "force_custom_plan"}))
        hnsw = ["SET LOCAL enable_sort = off"]
        await sizes(c, "before")
        async with engine.connect() as conn:
            await measure(conn, topics, "before, planner's choice", old)
            await measure(conn, topics, "before, HNSW (1.0 defaults)", old, hnsw)
            await measure(conn, topics, "before, HNSW (0.8 defaults)", old, hnsw + ["SET LOCAL hnsw.iterative_scan = off"])
        t = time.time()
        migrate("head")
        await c.execute("VACUUM ANALYZE")
        print(f"migrated to head in {time.time() - t:.0f} s")
        await sizes(c, "after")
        async with engine.connect() as conn:
            await measure(conn, topics, "after", nearest)
            get_settings().vector_exact_max_chunks = 0
            await measure(conn, topics, "after, index path forced", nearest, hnsw)
        await engine.dispose()
        await c.close()
    finally:
        admin = await _connect(ADMIN_DSN)
        await admin.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        await admin.close()


if __name__ == "__main__":
    asyncio.run(main())
