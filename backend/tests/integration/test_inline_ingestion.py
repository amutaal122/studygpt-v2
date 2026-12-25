import asyncio

from sqlalchemy import func, select

from app.config import Settings, get_settings
from app.ingestion import inline
from app.ingestion.inline import InlineIngestion
from app.main import app
from app.models import Chunk, Document, User
from tests.conftest import SECRET
from tests.integration.test_chat import hdr, make_client


def cfg(tmp_path):
    return Settings(jwt_secret=SECRET, upload_dir=str(tmp_path), ingestion_mode="inline")


async def wait_for(maker, doc_id, *wanted):
    for _ in range(100):
        async with maker() as s:
            doc = await s.get(Document, doc_id)
        if doc.status in wanted:
            return doc
        await asyncio.sleep(0.1)
    raise AssertionError(f"still {doc.status}")


async def test_upload_is_read_and_becomes_searchable(pg_sessionmaker, tmp_path):
    ing = InlineIngestion(pg_sessionmaker, cfg(tmp_path))
    await ing.start()
    app.state.ingestion = ing
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            app.dependency_overrides[get_settings] = lambda: cfg(tmp_path)
            files = {"file": ("bio.txt", b"Mitochondria make most of the ATP in a cell.", "text/plain")}
            r = await c.post("/documents", headers=hdr(), files=files)
            assert r.status_code == 201 and r.json()["status"] == "pending"
            await wait_for(pg_sessionmaker, r.json()["id"], "ready")
            hits = (await c.get("/search", headers=hdr(), params={"q": "mitochondria ATP"})).json()
            assert "Mitochondria" in str(hits)
    finally:
        await ing.stop()
        app.dependency_overrides.clear()


async def _add(maker, tmp_path, **docs):
    async with maker() as s:
        s.add(User(id="alice", plan_code="free"))
        await s.flush()
        for i, (name, status) in enumerate(docs.items()):
            f = tmp_path / f"{name}.txt"
            f.write_text(f"Text of {name}, long enough to index.", encoding="utf-8")
            s.add(Document(id=name, user_id="alice", filename=f.name, extension="txt", size_bytes=1, sha256=name,
                           storage_path=str(f), status=status))
        await s.commit()


async def test_restart_resumes_unfinished_documents_only(pg_sessionmaker, tmp_path):
    await _add(pg_sessionmaker, tmp_path, waiting="pending", interrupted="processing", bad="failed")
    ing = InlineIngestion(pg_sessionmaker, cfg(tmp_path))
    await ing.start()
    try:
        await wait_for(pg_sessionmaker, "waiting", "ready")
        await wait_for(pg_sessionmaker, "interrupted", "ready")
        async with pg_sessionmaker() as s:
            assert (await s.get(Document, "bad")).status == "failed"
            assert (await s.execute(select(func.count(Chunk.id)))).scalar_one() == 2
    finally:
        await ing.stop()


async def test_one_crash_is_retried_and_does_not_block_the_queue(pg_sessionmaker, tmp_path, monkeypatch):
    await _add(pg_sessionmaker, tmp_path, flaky="pending", doomed="pending", fine="pending")
    real, tries = inline.process, {"flaky": 0, "doomed": 0, "fine": 0}

    async def process(maker, doc_id, s):
        tries[doc_id] += 1
        if doc_id == "doomed" or (doc_id == "flaky" and tries["flaky"] == 1):
            raise ConnectionResetError("dropped")
        await real(maker, doc_id, s)

    monkeypatch.setattr(inline, "process", process)
    ing = InlineIngestion(pg_sessionmaker, cfg(tmp_path), retry_delay_s=0)
    await ing.start()
    try:
        await wait_for(pg_sessionmaker, "fine", "ready")
        await wait_for(pg_sessionmaker, "flaky", "ready")
        assert tries == {"flaky": 2, "doomed": 3, "fine": 1}
    finally:
        await ing.stop()
