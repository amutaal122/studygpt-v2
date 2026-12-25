import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.config import Settings, get_settings
from app.db import get_session
from app.ingestion.embedder import HashEmbedder
from app.ingestion.service import ingest_document
from app.main import app
from app.models import Chunk, Document, User
from tests.conftest import SECRET, make_token
from tests.integration.conftest import alembic


def test_migration_downgrade_and_upgrade_roundtrip(pg_database):
    assert alembic("downgrade", "base").returncode == 0
    assert alembic("upgrade", "head").returncode == 0
    check = alembic("check")  # models and migration must not drift
    assert check.returncode == 0, check.stdout + check.stderr


async def test_pgvector_cosine_search_ranks_relevant_chunk_first(pg_sessionmaker, tmp_path):
    f = tmp_path / "bio.txt"
    f.write_text(
        "Photosynthesis converts sunlight into chemical energy in chloroplasts.\n\n"
        "The French Revolution began in 1789 and reshaped European politics.\n\n"
        "Mitochondria are the powerhouse of the cell producing ATP.",
        encoding="utf-8",
    )
    emb = HashEmbedder(1024)
    async with pg_sessionmaker() as s:
        s.add(User(id="u1", plan_code="free"))
        await s.flush()  # Postgres enforces FK order; no ORM relationship orders these inserts
        s.add(Document(id="d1", user_id="u1", filename="bio.txt", extension="txt", size_bytes=1,
                       sha256="a" * 64, storage_path=str(f)))
        await s.commit()
        # tiny max_chars so each paragraph becomes its own chunk
        await ingest_document(s, "d1", emb, max_chars=90)

    qvec = emb.embed_query("how does photosynthesis use sunlight")
    async with pg_sessionmaker() as s:
        rows = (await s.execute(
            select(Chunk.text, Chunk.embedding.cosine_distance(qvec).label("d"))
            .order_by("d").limit(3)
        )).all()
    assert len(rows) == 3
    assert "Photosynthesis" in rows[0].text
    assert rows[0].d < rows[-1].d


async def test_full_text_search_and_cascade_delete(pg_sessionmaker, tmp_path):
    f = tmp_path / "n.txt"
    f.write_text("Ribosomes synthesize proteins from amino acids.", encoding="utf-8")
    async with pg_sessionmaker() as s:
        s.add(User(id="u1", plan_code="free"))
        await s.flush()  # Postgres enforces FK order; no ORM relationship orders these inserts
        s.add(Document(id="d1", user_id="u1", filename="n.txt", extension="txt", size_bytes=1,
                       sha256="b" * 64, storage_path=str(f)))
        await s.commit()
        await ingest_document(s, "d1", HashEmbedder(1024))

        hits = (await s.execute(
            select(func.count(Chunk.id)).where(
                text("to_tsvector('simple', chunks.text) @@ plainto_tsquery('simple', 'ribosomes')"))
        )).scalar_one()
        assert hits == 1

        await s.delete(await s.get(Document, "d1"))
        await s.commit()
        assert (await s.execute(select(func.count(Chunk.id)))).scalar_one() == 0  # ON DELETE CASCADE


async def test_unique_document_per_user_constraint(pg_sessionmaker):
    async with pg_sessionmaker() as s:
        s.add(User(id="u1", plan_code="free"))
        await s.flush()  # Postgres enforces FK order; no ORM relationship orders these inserts
        s.add(Document(user_id="u1", filename="a", extension="txt", size_bytes=1, sha256="c" * 64, storage_path="x"))
        await s.commit()
        s.add(Document(user_id="u1", filename="b", extension="txt", size_bytes=1, sha256="c" * 64, storage_path="y"))
        with pytest.raises(IntegrityError):
            await s.commit()


async def test_api_upload_to_ready_on_real_postgres(pg_sessionmaker, tmp_path):
    """HTTP upload -> real DB row -> ingestion -> chunks with page metadata."""
    queued: list[str] = []

    async def _session():
        async with pg_sessionmaker() as s:
            yield s

    from app.routers.documents import get_enqueuer

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, upload_dir=str(tmp_path), ingestion_mode="off")
    app.dependency_overrides[get_enqueuer] = lambda: queued.append
    headers = {"Authorization": f"Bearer {make_token('pg-user')}"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/documents", headers=headers,
                             files={"file": ("n.txt", b"Newton described gravity.", "text/plain")})
            assert r.status_code == 201 and r.json()["status"] == "pending"
            doc_id = r.json()["id"]
            assert queued == [doc_id]

            async with pg_sessionmaker() as s:
                await ingest_document(s, doc_id, HashEmbedder(1024))
            detail = (await c.get(f"/documents/{doc_id}", headers=headers)).json()
            usage = (await c.get("/me/usage", headers=headers)).json()
    finally:
        app.dependency_overrides.clear()

    assert detail["status"] == "ready" and detail["error"] is None
    assert usage["plan"] == "free" and usage["tokens_cap"] == 1_000_000
