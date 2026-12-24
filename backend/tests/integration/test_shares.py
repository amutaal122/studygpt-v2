from sqlalchemy import select

from app.main import app
from app.models import Card, Deck, Document, Note, ShareLink, Summary, User
from tests.integration.test_chat import hdr, make_client


async def _seed(maker):
    async with maker() as s:
        s.add(User(id="alice", email="alice@private.test", plan_code="free"))
        await s.flush()
        s.add(Document(id="doc-secret", user_id="alice", filename="cells.txt", extension="txt", size_bytes=1, sha256="s" * 64,
                       storage_path="", status="ready"))
        await s.flush()
        note = Note(user_id="alice", title="Cell notes", content="# Cells\n\nATP is made in mitochondria.")
        summ = Summary(user_id="alice", title="Summary: cells.txt", kind="brief", fingerprint="f",
                       content="Mitochondria make ATP [1].", document_ids=["doc-secret"], sections_used=1,
                       sections_total=1, sources=[{"n": 1, "document_id": "doc-secret", "chunk_id": "c1",
                                                   "filename": "cells.txt", "page": 2, "heading": None}])
        deck = Deck(user_id="alice", title="Cell deck", document_ids=["doc-secret"])
        s.add_all([note, summ, deck])
        await s.flush()
        s.add_all([Card(deck_id=deck.id, user_id="alice", ordinal=i, front=f"Q{i}", back=f"A{i}", topic="cells",
                        source={"document_id": "doc-secret", "quote": "q"}, repetitions=3, interval_days=9)
                   for i in range(3)])
        await s.commit()
        return note.id, summ.id, deck.id


async def test_share_public_view_and_stop_sharing(pg_sessionmaker, tmp_path):
    note_id, summ_id, deck_id = await _seed(pg_sessionmaker)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            before = (await c.get(f"/shares/note/{note_id}", headers=hdr())).json()
            made = (await c.post("/shares", headers=hdr(), json={"kind": "note", "item_id": note_id})).json()
            again = (await c.post("/shares", headers=hdr(), json={"kind": "note", "item_id": note_id})).json()
            status = (await c.get(f"/shares/note/{note_id}", headers=hdr())).json()
            pub_note = await c.get(f"/public/{made['token']}")  # no sign-in
            s_tok = (await c.post("/shares", headers=hdr(), json={"kind": "summary", "item_id": summ_id})).json()["token"]
            d_tok = (await c.post("/shares", headers=hdr(), json={"kind": "deck", "item_id": deck_id})).json()["token"]
            pub_summ = (await c.get(f"/public/{s_tok}")).json()
            pub_deck = (await c.get(f"/public/{d_tok}")).json()
            foreign = [await c.post("/shares", headers=hdr("mallory"), json={"kind": "note", "item_id": note_id}),
                       await c.get(f"/shares/note/{note_id}", headers=hdr("mallory"))]
            await c.delete(f"/shares/note/{note_id}", headers=hdr("mallory"))  # cannot stop alice's link
            still = await c.get(f"/public/{made['token']}")
            stopped = await c.delete(f"/shares/note/{note_id}", headers=hdr())
            dead = await c.get(f"/public/{made['token']}")
            unknown = await c.get("/public/not-a-real-token")
            bad_kind = await c.post("/shares", headers=hdr(), json={"kind": "quiz", "item_id": note_id})
    finally:
        app.dependency_overrides.clear()
    assert before == {"token": None} and made["token"] == again["token"] == status["token"] and len(made["token"]) >= 20
    assert pub_note.status_code == 200 and pub_note.json()["content"].startswith("# Cells")
    text = pub_note.text + str(pub_summ) + str(pub_deck)
    assert "alice" not in text and "doc-secret" not in text and "repetitions" not in text  # nothing private leaks
    assert pub_summ["sources"] == [{"n": 1, "filename": "cells.txt", "page": 2}]
    assert [c["front"] for c in pub_deck["cards"]] == ["Q0", "Q1", "Q2"] and set(pub_deck["cards"][0]) == {"front", "back", "topic"}
    assert [r.status_code for r in foreign] == [404, 404] and still.status_code == 200
    assert stopped.status_code == 204 and dead.status_code == 404 and unknown.status_code == 404
    assert bad_kind.status_code == 422


async def test_save_a_copy_gives_fresh_independent_items(pg_sessionmaker, tmp_path):
    note_id, summ_id, deck_id = await _seed(pg_sessionmaker)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            toks = {k: (await c.post("/shares", headers=hdr(), json={"kind": k, "item_id": i})).json()["token"]
                    for k, i in (("note", note_id), ("summary", summ_id), ("deck", deck_id))}
            anon = await c.post(f"/public/{toks['deck']}/copy")
            deck_copy = (await c.post(f"/public/{toks['deck']}/copy", headers=hdr("bob"))).json()
            note_copy = (await c.post(f"/public/{toks['note']}/copy", headers=hdr("bob"))).json()
            summ_copy = (await c.post(f"/public/{toks['summary']}/copy", headers=hdr("bob"))).json()
            bob_deck = (await c.get(f"/flashcards/decks/{deck_copy['id']}", headers=hdr("bob")))
            bob_note = (await c.get(f"/notes/{summ_copy['id']}", headers=hdr("bob"))).json()
    finally:
        app.dependency_overrides.clear()
    assert anon.status_code == 401
    assert deck_copy["kind"] == "deck" and note_copy["kind"] == "note" and summ_copy["kind"] == "note"
    assert bob_deck.status_code == 200
    assert bob_note["title"] == "Summary: cells.txt" and "Mitochondria make ATP [1]." in bob_note["content"]
    assert "[1] cells.txt, p. 2" in bob_note["content"]
    async with pg_sessionmaker() as s:
        cards = (await s.execute(select(Card).where(Card.user_id == "bob"))).scalars().all()
        copied_deck = await s.get(Deck, deck_copy["id"])
    assert len(cards) == 3 and all(c.repetitions == 0 and c.source == {} for c in cards)  # fresh, no owner links
    assert copied_deck.document_ids == [] and copied_deck.user_id == "bob"


async def test_deleting_the_item_kills_the_link(pg_sessionmaker, tmp_path):
    note_id, _, _ = await _seed(pg_sessionmaker)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            tok = (await c.post("/shares", headers=hdr(), json={"kind": "note", "item_id": note_id})).json()["token"]
            await c.delete(f"/notes/{note_id}", headers=hdr())
            gone = await c.get(f"/public/{tok}")
    finally:
        app.dependency_overrides.clear()
    assert gone.status_code == 404
    async with pg_sessionmaker() as s:
        assert (await s.execute(select(ShareLink))).scalars().all() == []  # the dead link was dropped
