from pathlib import Path

from sqlalchemy import func, select

from app.main import app
from app.models import Chunk, Document, Summary
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_quiz import add_doc


async def test_delete_removes_document_chunks_and_file_but_keeps_saved_summaries(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    async with pg_sessionmaker() as s:
        s.add(Summary(user_id="alice", title="t", kind="brief", document_ids=["d1"], fingerprint="f",
                      content="x [1]", sources=[], sections_used=1, sections_total=1))
        await s.commit()
        path = Path((await s.get(Document, "d1")).storage_path)
        assert (await s.scalar(select(func.count()).select_from(Chunk))) > 0
    assert path.exists()
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.delete("/documents/d1", headers=hdr())
            again = await c.delete("/documents/d1", headers=hdr())
            got = await c.get("/documents/d1", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 204 and again.status_code == 404 and got.status_code == 404
    assert not path.exists()
    async with pg_sessionmaker() as s:
        assert await s.get(Document, "d1") is None
        assert (await s.scalar(select(func.count()).select_from(Chunk))) == 0
        assert (await s.scalar(select(func.count()).select_from(Summary))) == 1


async def test_cannot_delete_another_users_document_and_requires_auth(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            other = await c.delete("/documents/d1", headers=hdr("mallory"))
            anon = await c.delete("/documents/d1")
    finally:
        app.dependency_overrides.clear()
    assert other.status_code == 404 and anon.status_code == 401
    async with pg_sessionmaker() as s:
        assert await s.get(Document, "d1") is not None
