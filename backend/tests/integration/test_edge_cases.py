import asyncio

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.main import app
from app.models import Document, Note, Summary, SummaryDocument, User
from tests.integration.test_chat import hdr, make_client


async def _user_with_summary(maker):
    async with maker() as s:
        s.add(User(id="alice", email="a@x.test", plan_code="free"))
        await s.flush()
        for i in (1, 2):
            s.add(Document(id=f"d{i}", user_id="alice", filename=f"{i}.txt", extension="txt", size_bytes=1,
                           sha256=str(i) * 64, storage_path="", status="ready"))
        await s.flush()
        summ = Summary(user_id="alice", title="S", kind="brief", fingerprint="f", content="c", document_ids=["d1", "d2"],
                       sections_used=1, sections_total=1, sources=[])
        s.add(summ)
        await s.commit()
        return summ.id


async def test_bad_input_gets_a_clean_4xx_never_a_500(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            nul = await c.post("/notes", headers=hdr(), json={"title": "a\x00b", "content": "hello\x00world"})
            huge = await c.post("/notes", headers=hdr(), json={"title": "t", "content": "x" * 300_000})
            broken = await c.post("/notes", headers={**hdr(), "content-type": "application/json"}, content=b"{not json")
            no_auth = await c.get("/notes")
            garbage = await c.get("/notes", headers={"Authorization": "Bearer nonsense"})
            long_id = await c.get("/notes/" + "9" * 5000, headers=hdr())
            odd_id = await c.get("/notes/%00%ff", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert nul.status_code in (200, 201, 422) and nul.status_code != 500
    assert huge.status_code in (413, 422)
    assert broken.status_code == 422
    assert no_auth.status_code == 401 and garbage.status_code == 401
    assert long_id.status_code in (404, 422) and odd_id.status_code in (404, 422)
    for r in (nul, huge, broken, no_auth, garbage, long_id, odd_id):
        assert r.headers["content-type"].startswith("application/json")


async def test_deleting_a_document_keeps_the_summary_and_drops_only_the_link(pg_sessionmaker):
    sid = await _user_with_summary(pg_sessionmaker)
    async with pg_sessionmaker() as s:
        await s.delete(await s.get(Document, "d1"))
        await s.commit()
    async with pg_sessionmaker() as s:
        summ = await s.get(Summary, sid)
        assert summ is not None and list(summ.document_ids) == ["d2"]


async def test_deleting_a_user_cascades_everything_they_own(pg_sessionmaker):
    sid = await _user_with_summary(pg_sessionmaker)
    async with pg_sessionmaker() as s:
        s.add(Note(user_id="alice", title="n", content="c"))
        await s.commit()
    async with pg_sessionmaker() as s:
        await s.execute(text("DELETE FROM users WHERE id = 'alice'"))
        await s.commit()
    async with pg_sessionmaker() as s:
        assert (await s.execute(select(Summary))).first() is None
        assert (await s.execute(select(Document))).first() is None
        assert (await s.execute(select(Note))).first() is None
        assert (await s.execute(select(SummaryDocument))).first() is None


@pytest.mark.parametrize("sql", [
    "UPDATE documents SET status = 'bogus' WHERE id = 'd1'",
    "UPDATE documents SET size_bytes = -5 WHERE id = 'd1'",
    "UPDATE summaries SET kind = 'nonsense'",
])
async def test_the_database_itself_rejects_impossible_values(pg_sessionmaker, sql):
    await _user_with_summary(pg_sessionmaker)
    async with pg_sessionmaker() as s:
        with pytest.raises(IntegrityError):
            await s.execute(text(sql))
            await s.commit()


async def test_a_link_to_a_missing_document_is_refused(pg_sessionmaker):
    sid = await _user_with_summary(pg_sessionmaker)
    async with pg_sessionmaker() as s:
        s.add(SummaryDocument(summary_id=sid, document_id="ghost", position=5))
        with pytest.raises(IntegrityError):
            await s.commit()


async def test_two_identical_uploads_at_once_make_one_document_and_no_error(pg_sessionmaker, tmp_path):
    async with pg_sessionmaker() as s:
        s.add(User(id="user-1", email="u@x.test", plan_code="free"))
        await s.commit()
    body = b"Mitochondria make ATP. " * 20
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            files = {"file": ("cells.txt", body, "text/plain")}
            rs = await asyncio.gather(*[c.post("/documents", headers=hdr("user-1"), files=files) for _ in range(4)])
    finally:
        app.dependency_overrides.clear()
    assert all(r.status_code in (200, 201) for r in rs), [(r.status_code, r.text[:120]) for r in rs]
    assert len({r.json()["id"] for r in rs}) == 1
    async with pg_sessionmaker() as s:
        assert len((await s.execute(select(Document))).scalars().all()) == 1
