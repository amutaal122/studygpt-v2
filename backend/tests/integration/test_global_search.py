from app.main import app
from app.models import Conversation, Deck, Note, Summary, User
from tests.integration.test_chat import hdr, make_client


async def _seed(session):
    """Create a user, note, summary, conversation and deck for alice."""
    user = await session.get(User, "alice")
    if not user:
        user = User(id="alice", email="alice@test", plan_code="free")
        session.add(user)
        await session.flush()
    session.add(Note(user_id="alice", title="Cell biology", content="Mitochondria produce ATP."))
    session.add(Summary(user_id="alice", title="Summary: cells.txt", kind="brief",
                        content="Mitochondria are the powerhouse. [1]", sources=[], fingerprint="x",
                        document_ids=[], sections_used=1, sections_total=1))
    session.add(Conversation(user_id="alice", title="What produces energy for cells?"))
    session.add(Deck(user_id="alice", title="Cell flashcards"))
    await session.commit()


async def test_search_finds_across_types_and_is_owner_only(pg_sessionmaker, tmp_path):
    async with pg_sessionmaker() as s:
        await _seed(s)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = (await c.get("/global-search?q=cell", headers=hdr())).json()
            types = {x["type"] for x in r}
            mallory = (await c.get("/global-search?q=cell", headers=hdr("mallory"))).json()
            anon = await c.get("/global-search?q=cell")
    finally:
        app.dependency_overrides.clear()
    assert len(r) >= 3  # note, summary, conversation, deck — at least 3 hit "cell"
    assert {"note", "summary", "chat", "deck"} == types
    assert all(isinstance(x["url"], str) for x in r)
    assert mallory == [] and anon.status_code == 401


async def test_search_returns_snippets_for_content_matches(pg_sessionmaker, tmp_path):
    async with pg_sessionmaker() as s:
        await _seed(s)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = (await c.get("/global-search?q=mitochondria", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    notes = [x for x in r if x["type"] == "note"]
    assert len(notes) == 1 and "Mitochondria" in notes[0]["snippet"]


async def test_search_validates_query(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            empty = await c.get("/global-search?q=", headers=hdr())
            missing = await c.get("/global-search", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert empty.status_code == 422 and missing.status_code == 422
