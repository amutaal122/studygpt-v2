"""Flashcards from a note, the Today panel, and rate limits."""
import json
import uuid
from datetime import timedelta

from app.flashcards.generate import note_chunks
from app.main import app
from app.ratelimit import NoLimiter, RedisLimiter, get_limiter
from app.routers import plans as plans_mod
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client

NOTE = ("# Cell energy\n\nMitochondria produce most of the cell's ATP through aerobic respiration.\n\n"
        "Ribosomes build proteins by translating messenger RNA into chains of amino acids.\n\n"
        "The nucleus stores the cell's DNA and controls gene expression.")


def cards_json(*cards):
    return json.dumps({"cards": [{"front": f, "back": b, "source": 1, "quote": q, "topic": "cells"} for f, b, q in cards]})


GOOD = cards_json(
    ("What produces most of the cell's ATP?", "Mitochondria", "Mitochondria produce most of the cell's ATP through aerobic respiration."),
    ("What do ribosomes build?", "Proteins", "Ribosomes build proteins by translating messenger RNA into chains of amino acids."),
    ("Where is the cell's DNA stored?", "In the nucleus", "The nucleus stores the cell's DNA and controls gene expression."),
    ("Made-up card", "Not in the note", "This sentence is not in the note at all, so it must be dropped."),
)


def test_note_chunks_split_by_paragraph_and_cap_size():
    chunks = note_chunks("T", "a" * 10 + "\n\n" + "b" * 2000 + "\n\n" + "c" * 10)
    assert all(len(c.text) <= 1500 for c in chunks) and chunks[0].text.startswith("a") and chunks[-1].text.endswith("c")
    assert [c.n for c in chunks] == list(range(1, len(chunks) + 1)) and note_chunks("T", "   ") == []


async def test_flashcards_from_a_note_keep_quotes_and_drop_invented_cards(pg_sessionmaker, tmp_path):
    llm = ScriptedProvider([GOOD])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            nid = (await c.post("/notes", headers=hdr(), json={"title": "Cell energy", "content": NOTE})).json()["id"]
            short = (await c.post("/notes", headers=hdr(), json={"title": "x", "content": "too short"})).json()["id"]
            r = await c.post(f"/notes/{nid}/flashcards", headers=hdr(), json={"n_cards": 3})
            deck = (await c.get(f"/flashcards/decks/{r.json()['id']}", headers=hdr())).json()
            too_short = await c.post(f"/notes/{short}/flashcards", headers=hdr(), json={})
            foreign = await c.post(f"/notes/{nid}/flashcards", headers=hdr("mallory"), json={})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201 and r.json()["count"] == 3 and r.json()["title"] == "Flashcards: Cell energy"
    assert "<source id=\"1\"" in llm.prompts[0][0]["content"] and "Mitochondria produce" in llm.prompts[0][0]["content"]
    cards = deck["cards"]
    assert {c["front"] for c in cards} == {"What produces most of the cell's ATP?", "What do ribosomes build?",
                                          "Where is the cell's DNA stored?"}
    assert all(c["source"]["note_id"] == nid and "document_id" not in c["source"] for c in cards)
    assert too_short.status_code == 422 and foreign.status_code == 404


async def test_today_lists_due_cards_plan_tasks_and_focus(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            empty = (await c.get("/today", headers=hdr())).json()
            exam = (plans_mod._today() + timedelta(days=6)).isoformat()
            plan = (await c.post("/plans", headers=hdr(), json={"title": "Bio", "exam_date": exam, "topics": ["Cells", "Genes"]})).json()
            await c.post("/focus", headers=hdr(), json={"minutes": 25})
            t = (await c.get("/today", headers=hdr())).json()
            other = (await c.get("/today", headers=hdr("mallory"))).json()
    finally:
        app.dependency_overrides.clear()
    assert empty["cards_due"] == 0 and empty["tasks"] == [] and empty["focus_minutes"] == 0
    assert t["focus_minutes"] == 25 and t["tasks"] and all(x["plan_id"] == plan["id"] for x in t["tasks"])
    assert t["tasks"][0]["text"].startswith("Study: Cells") and t["tasks"][0]["days_left"] == 6
    assert other["tasks"] == [] and other["focus_minutes"] == 0


class CountingLimiter:
    def __init__(self):
        self.counts: dict[str, int] = {}

    async def hit(self, key, limit, window_s):
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key] <= limit


async def test_public_view_and_ai_requests_are_rate_limited(pg_sessionmaker, tmp_path):
    limiter = CountingLimiter()
    llm = ScriptedProvider(["Fixed."])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm], public_views_per_minute=2,
                                     ai_requests_per_minute=2) as c:
            app.dependency_overrides[get_limiter] = lambda: limiter
            nid = (await c.post("/notes", headers=hdr(), json={"title": "t", "content": "x"})).json()["id"]
            tok = (await c.post("/shares", headers=hdr(), json={"kind": "note", "item_id": nid})).json()["token"]
            views = [(await c.get(f"/public/{tok}")).status_code for _ in range(3)]
            ai = [(await c.post(f"/notes/{nid}/assist", headers=hdr(), json={"action": "fix", "text": "teh"})).status_code
                  for _ in range(3)]
            other_user = await c.post("/notes", headers=hdr("bob"), json={"title": "b", "content": "y"})
    finally:
        app.dependency_overrides.clear()
    assert views == [200, 200, 429] and ai == [200, 200, 429] and llm.calls == 2
    assert other_user.status_code == 201  # plain CRUD is not rate limited


async def test_redis_limiter_counts_per_window_and_fails_open():
    key = f"test:{uuid.uuid4()}"
    real = RedisLimiter("redis://localhost:6379/0")
    assert [await real.hit(key, 2, 60) for _ in range(3)] == [True, True, False]
    down = RedisLimiter("redis://localhost:1/0")  # nothing listens there
    assert await down.hit(key, 1, 60) and await down.hit(key, 1, 60)  # allowed: never blocks when Redis is down
    assert await NoLimiter().hit(key, 0, 60)
