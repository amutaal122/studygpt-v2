import json

from sqlalchemy import select, update

from app.main import app
from app.models import Card, Plan, Review, UsageLedger
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_quiz import P1, P2, Q1, Q2, add_doc


def cj(*cards):
    return json.dumps({"cards": list(cards)})


def c1(**kw):
    return {"front": "What do mitochondria generate?", "back": "Most of the cell's ATP.", "source": 1, "quote": Q1,
            "topic": "Mitochondria", **kw}


def c2(**kw):
    return {"front": "What do ribosomes do?", "back": "Synthesize proteins from mRNA.", "source": 2, "quote": Q2,
            "topic": "Ribosomes", **kw}


async def make_deck(c, n=2):
    r = await c.post("/flashcards/decks", headers=hdr(), json={"n_cards": n})
    assert r.status_code == 201, r.text
    return r.json()


async def test_generate_deck_persists_source_backed_cards(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([cj(c1(), c2())])]) as c:
            deck = await make_deck(c)
            listing = (await c.get("/flashcards/decks", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert deck["count"] == 2 and listing[0]["cards"] == 2 and listing[0]["due"] == 2
    async with pg_sessionmaker() as s:
        cards = (await s.execute(select(Card).order_by(Card.ordinal))).scalars().all()
        led = (await s.execute(select(UsageLedger).where(UsageLedger.feature == "flashcards"))).scalars().all()
    assert cards[0].source["quote"] == Q1 and cards[0].source["filename"] == "cells.txt" and len(led) == 1


async def test_invented_card_dropped_and_all_invalid_is_502(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    fake = c2(front="Why is the sky blue?", quote="The sky is blue because of Rayleigh scattering of light.")
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([cj(c1(), fake)])]) as c:
            ok = await make_deck(c, 2)
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([cj(fake), cj(fake)])]) as c:
            bad = await c.post("/flashcards/decks", headers=hdr(), json={"n_cards": 2})
    finally:
        app.dependency_overrides.clear()
    assert ok["count"] == 1 and bad.status_code == 502


async def test_no_documents_is_422(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([cj(c1())])]) as c:
            r = await c.post("/flashcards/decks", headers=hdr(), json={})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 422


async def test_review_flow_due_and_stats(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([cj(c1(), c2())])]) as c:
            deck = await make_deck(c)
            due = (await c.get("/flashcards/due", headers=hdr())).json()
            first = due["cards"][0]
            assert due["count"] == 2 and first["next_intervals"]["again"] == "10m" and first["new"] is True
            good = await c.post(f"/flashcards/cards/{first['id']}/review", headers=hdr(), json={"rating": "good"})
            again = await c.post(f"/flashcards/cards/{deck['cards'][1]['id']}/review", headers=hdr(), json={"rating": "again"})
            bad = await c.post(f"/flashcards/cards/{first['id']}/review", headers=hdr(), json={"rating": "meh"})
            due2 = (await c.get("/flashcards/due", headers=hdr())).json()
            stats = (await c.get("/flashcards/stats", headers=hdr())).json()
            # time travel: the 10-minute relearn card becomes due again
            async with pg_sessionmaker() as s:
                await s.execute(update(Card).where(Card.id == deck["cards"][1]["id"]).values(due_at=Card.created_at))
                await s.commit()
            due3 = (await c.get("/flashcards/due", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert good.json()["interval_days"] == 1 and again.json()["lapses"] == 1 and bad.status_code == 422
    assert due2["count"] == 0
    assert stats["reviewed_today"] == 2 and stats["new"] == 0 and stats["retention_30d"] == 0.5
    assert due3["count"] == 1
    async with pg_sessionmaker() as s:
        assert len((await s.execute(select(Review))).scalars().all()) == 2


async def test_edit_add_delete_and_ownership(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([cj(c1(), c2())])]) as c:
            deck = await make_deck(c)
            cid = deck["cards"][0]["id"]
            edited = await c.patch(f"/flashcards/cards/{cid}", headers=hdr(), json={"back": "ATP, mostly."})
            blank = await c.patch(f"/flashcards/cards/{cid}", headers=hdr(), json={"front": "   "})
            added = await c.post(f"/flashcards/decks/{deck['id']}/cards", headers=hdr(), json={"front": "Q?", "back": "A"})
            foreign = [await c.get(f"/flashcards/decks/{deck['id']}", headers=hdr("mallory")),
                       await c.patch(f"/flashcards/cards/{cid}", headers=hdr("mallory"), json={"back": "x"}),
                       await c.post(f"/flashcards/cards/{cid}/review", headers=hdr("mallory"), json={"rating": "good"}),
                       await c.delete(f"/flashcards/cards/{cid}", headers=hdr("mallory")),
                       await c.get(f"/flashcards/decks/{deck['id']}/export", headers=hdr("mallory"))]
            deleted = await c.delete(f"/flashcards/cards/{cid}", headers=hdr())
            after = (await c.get(f"/flashcards/decks/{deck['id']}", headers=hdr())).json()
            gone = await c.delete(f"/flashcards/decks/{deck['id']}", headers=hdr())
            nodeck = await c.get(f"/flashcards/decks/{deck['id']}", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert edited.json()["back"] == "ATP, mostly." and blank.status_code == 422
    assert added.status_code == 201 and added.json()["source"] == {}
    assert [r.status_code for r in foreign] == [404] * 5
    assert deleted.status_code == 204 and len(after["cards"]) == 2
    assert gone.status_code == 204 and nodeck.status_code == 404


async def test_export_neutralises_formula_injection_and_tabs(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([cj(c1())])]) as c:
            deck = await make_deck(c, 1)
            await c.post(f"/flashcards/decks/{deck['id']}/cards", headers=hdr(),
                         json={"front": '=HYPERLINK("http://evil","x")', "back": "a\tb\nc", "topic": "my topic"})
            r = await c.get(f"/flashcards/decks/{deck['id']}/export", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    lines = r.text.strip("\n").split("\n")
    assert len(lines) == 2 and all(l.count("\t") == 2 for l in lines)
    assert lines[1].startswith(" =HYPERLINK") and "a b c" in lines[1] and lines[1].endswith("my_topic")


async def test_quota_blocks_generation_but_not_review(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([cj(c1(), c2())])]) as c:
            deck = await make_deck(c)
            async with pg_sessionmaker() as s:
                await s.execute(update(Plan).where(Plan.code == "free").values(monthly_token_cap=10))
                s.add(UsageLedger(user_id="alice", feature="chat", model="x", tokens_in=500, tokens_out=500))
                await s.commit()
            blocked = await c.post("/flashcards/decks", headers=hdr(), json={})
            rev = await c.post(f"/flashcards/cards/{deck['cards'][0]['id']}/review", headers=hdr(), json={"rating": "easy"})
    finally:
        app.dependency_overrides.clear()
    assert blocked.status_code == 429 and blocked.json()["detail"]["upgrade"] is True
    assert rev.status_code == 200


async def test_card_cap(pg_sessionmaker, tmp_path, monkeypatch):
    from app.routers import flashcards as fc
    await add_doc(pg_sessionmaker, tmp_path)
    monkeypatch.setattr(fc, "MAX_CARDS_PER_USER", 2)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider([cj(c1(), c2())])]) as c:
            deck = await make_deck(c)
            r = await c.post(f"/flashcards/decks/{deck['id']}/cards", headers=hdr(), json={"front": "Q", "back": "A"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 402


async def test_cards_already_made_survive_a_retry_with_every_provider_down(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([cj(c1())], fail_on_call={1})
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            deck = await make_deck(c, 2)
    finally:
        app.dependency_overrides.clear()
    assert deck["count"] == 1 and llm.calls == 2
