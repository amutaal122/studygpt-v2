import datetime as dt
import json
from pathlib import Path

from sqlalchemy import func, select

from app.main import app
from app.models import (
    Card, Chunk, Conversation, Deck, Document, Message, Note, Quiz, QuizQuestion, ShareLink, StudyPlan, Summary, User,
    UsageLedger, UserApiKey,
)
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_quiz import add_doc


async def seed(maker, uid):
    async with maker() as s:
        s.add_all([
            Note(id=f"n-{uid}", user_id=uid, title="Note", content="mine"),
            Summary(id=f"s-{uid}", user_id=uid, title="S", kind="brief", document_ids=[], fingerprint="f", content="x [1]",
                    sources=[], sections_used=1, sections_total=1),
            Conversation(id=f"c-{uid}", user_id=uid, title="Chat"),
            StudyPlan(id=f"p-{uid}", user_id=uid, title="Plan", exam_date=dt.date(2027, 1, 1), minutes_per_day=30),
            Deck(id=f"d-{uid}", user_id=uid, title="Deck"),
            Quiz(id=f"q-{uid}", user_id=uid, title="Quiz", difficulty="easy", document_ids=[], requested=1, model="m"),
            ShareLink(token=f"tok-{uid}", user_id=uid, kind="note", item_id=f"n-{uid}"),
            UserApiKey(user_id=uid, provider="groq", key_encrypted="SECRET-CIPHERTEXT", hint="abcd"),
            UsageLedger(user_id=uid, feature="chat", model="m", tokens_in=5, tokens_out=5),
        ])
        await s.flush()
        s.add_all([Message(conversation_id=f"c-{uid}", role="user", content=f"hello from {uid}"),
                   Card(deck_id=f"d-{uid}", user_id=uid, ordinal=0, front="F", back="B")])
        await s.commit()


async def test_export_has_only_my_data_and_never_secrets_or_server_paths(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    await seed(pg_sessionmaker, "alice")
    await add_doc(pg_sessionmaker, tmp_path, "bob", "d2")
    await seed(pg_sessionmaker, "bob")
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.get("/me/export", headers=hdr())
            anon = await c.get("/me/export")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200 and anon.status_code in (401, 403)
    assert "attachment" in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    d = json.loads(r.text)
    assert d["account"]["id"] == "alice" and [x["id"] for x in d["documents"]] == ["d1"]
    assert d["conversations"][0]["messages"][0]["content"] == "hello from alice"
    assert d["flashcard_decks"][0]["cards"][0]["front"] == "F" and d["notes"][0]["content"] == "mine"
    assert d["own_api_keys"] == [{"provider": "groq", "hint": "abcd"}]
    assert "SECRET-CIPHERTEXT" not in r.text and "storage_path" not in r.text and "bob" not in r.text


async def test_delete_data_needs_confirmation_then_wipes_mine_but_keeps_account_usage_and_others(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    await seed(pg_sessionmaker, "alice")
    await add_doc(pg_sessionmaker, tmp_path, "bob", "d2")
    await seed(pg_sessionmaker, "bob")
    async with pg_sessionmaker() as s:
        path = Path((await s.get(Document, "d1")).storage_path)
        s.add(QuizQuestion(quiz_id="q-alice", ordinal=0, type="short", question="Q?", answer="a"))
        await s.commit()
    assert path.exists()
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            no = await c.post("/me/delete-data", headers=hdr(), json={"confirm": "yes"})
            bad = await c.post("/me/delete-data", headers=hdr(), json={})
            assert (await c.get("/documents", headers=hdr())).json()
            r = await c.post("/me/delete-data", headers=hdr(), json={"confirm": "DELETE"})
            again = await c.post("/me/delete-data", headers=hdr(), json={"confirm": "DELETE"})
            mine = await c.get("/documents", headers=hdr())
            theirs = await c.get("/documents", headers=hdr("bob"))
    finally:
        app.dependency_overrides.clear()
    assert no.status_code == 422 and bad.status_code == 422
    assert r.status_code == 200 and r.json()["deleted"]["documents"] == 1 and again.status_code == 200
    assert mine.json() == [] and len(theirs.json()) == 1
    assert not path.exists()
    async with pg_sessionmaker() as s:
        for model in (Note, Summary, Conversation, StudyPlan, Deck, Quiz, ShareLink, UserApiKey, Document, Card, Message):
            col = getattr(model, "user_id", None)
            if col is not None:
                assert await s.scalar(select(func.count()).select_from(model).where(col == "alice")) == 0, model
        assert await s.scalar(select(func.count()).select_from(Message)) == 1  # only bob's message left
        assert await s.scalar(select(func.count()).select_from(Chunk).where(Chunk.document_id == "d1")) == 0
        assert await s.scalar(select(func.count()).select_from(QuizQuestion)) == 0
        assert await s.get(User, "alice") is not None  # the account and plan stay
        assert await s.scalar(select(func.count()).select_from(UsageLedger).where(UsageLedger.user_id == "alice")) == 1  # quota cannot be reset this way
        assert await s.scalar(select(func.count()).select_from(Note).where(Note.user_id == "bob")) == 1
