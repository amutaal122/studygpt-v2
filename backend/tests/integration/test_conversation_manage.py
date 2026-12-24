from sqlalchemy import func, select

from app.main import app
from app.models import Conversation, Message, UsageLedger
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import PHOTO, _ingest, hdr, make_client
from tests.integration.test_suggestions import chat_once


async def _chat(pg_sessionmaker, tmp_path, c):
    return (await chat_once(c))[0]


async def test_rename_trims_validates_and_keeps_list_order(pg_sessionmaker, tmp_path):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", PHOTO)
    llm = ScriptedProvider(["Plants make glucose using light [1]."])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            cid = await _chat(pg_sessionmaker, tmp_path, c)
            before = (await c.get("/conversations", headers=hdr())).json()[0]["updated_at"]
            r = await c.patch(f"/conversations/{cid}", headers=hdr(), json={"title": "  Photosynthesis \n notes "})
            blank = await c.patch(f"/conversations/{cid}", headers=hdr(), json={"title": "   "})
            long = await c.patch(f"/conversations/{cid}", headers=hdr(), json={"title": "x" * 201})
            foreign = await c.patch(f"/conversations/{cid}", headers=hdr("mallory"), json={"title": "hacked"})
            anon = await c.patch(f"/conversations/{cid}", json={"title": "x"})
            listed = (await c.get("/conversations", headers=hdr())).json()[0]
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200 and r.json()["title"] == "Photosynthesis notes"
    assert blank.status_code == 422 and long.status_code == 422 and foreign.status_code == 404 and anon.status_code == 401
    assert listed["title"] == "Photosynthesis notes" and listed["updated_at"] == before


async def test_delete_removes_messages_keeps_usage_and_is_owner_only(pg_sessionmaker, tmp_path):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", PHOTO)
    llm = ScriptedProvider(["Plants make glucose using light [1]."])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            cid = await _chat(pg_sessionmaker, tmp_path, c)
            foreign = await c.delete(f"/conversations/{cid}", headers=hdr("mallory"))
            r = await c.delete(f"/conversations/{cid}", headers=hdr())
            again = await c.delete(f"/conversations/{cid}", headers=hdr())
            msgs = await c.get(f"/conversations/{cid}/messages", headers=hdr())
            listed = (await c.get("/conversations", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert foreign.status_code == 404 and r.status_code == 204 and again.status_code == 404
    assert msgs.status_code == 404 and listed == []
    async with pg_sessionmaker() as s:
        assert await s.scalar(select(func.count()).select_from(Message)) == 0
        assert await s.scalar(select(func.count()).select_from(Conversation)) == 0
        assert await s.scalar(select(func.count()).select_from(UsageLedger).where(UsageLedger.feature == "chat")) == 1
