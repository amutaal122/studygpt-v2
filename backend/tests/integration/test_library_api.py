import json

from sqlalchemy import select

from app.main import app
from app.models import LibraryChunk, LibrarySource, User
from tests.fakes import FakeProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_search import EMB, _ingest

PHOTO = "Photosynthesis converts light energy into glucose inside the chloroplasts of plant cells."
SECRET_NOTE = "My private diary says the zebra-banana-quartz plan starts on Monday."


async def _seed_library(maker, *, status="ready"):
    async with maker() as s:
        src = LibrarySource(slug="wiki-photosynthesis", kind="wikipedia", title="Photosynthesis", subject="Biology",
                            url="https://en.wikipedia.org/wiki/Photosynthesis", license="CC BY-SA 4.0",
                            license_url="https://creativecommons.org/licenses/by-sa/4.0/",
                            attribution="Wikipedia contributors", status=status)
        s.add(src)
        await s.flush()
        s.add(LibraryChunk(source_id=src.id, ordinal=0, text=PHOTO, heading="Overview",
                           embedding=EMB.embed_documents([PHOTO])[0]))
        await s.commit()


async def test_library_requires_auth(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            assert (await c.get("/library/sources")).status_code == 401
            assert (await c.get("/library/search", params={"q": "photosynthesis"})).status_code == 401
    finally:
        app.dependency_overrides.clear()


async def test_sources_list_only_ready_sources_with_license(pg_sessionmaker, tmp_path):
    await _seed_library(pg_sessionmaker)
    async with pg_sessionmaker() as s:
        s.add(LibrarySource(slug="pending-one", kind="wikipedia", title="Pending", subject="Biology", url="https://x",
                            license="CC BY-SA 4.0", license_url="https://y", attribution="a", status="pending"))
        await s.commit()
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            rows = (await c.get("/library/sources", headers=hdr())).json()
            assert [r["slug"] for r in rows] == ["wiki-photosynthesis"]
            assert rows[0]["license"] == "CC BY-SA 4.0" and rows[0]["attribution"] == "Wikipedia contributors"
    finally:
        app.dependency_overrides.clear()


async def test_search_returns_attribution_and_ignores_unready_sources(pg_sessionmaker, tmp_path):
    await _seed_library(pg_sessionmaker)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            hits = (await c.get("/library/search", params={"q": "photosynthesis glucose chloroplasts"}, headers=hdr())).json()
            assert hits and hits[0]["source_slug"] == "wiki-photosynthesis"
            assert hits[0]["url"].startswith("https://") and hits[0]["license"] == "CC BY-SA 4.0"
            assert hits[0]["attribution"] == "Wikipedia contributors" and "glucose" in hits[0]["snippet"]
            assert (await c.get("/library/search", params={"q": "photosynthesis", "subject": "History"},
                                headers=hdr())).json() == []
    finally:
        app.dependency_overrides.clear()


async def test_a_users_documents_never_appear_in_library_search(pg_sessionmaker, tmp_path):
    await _seed_library(pg_sessionmaker)
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", SECRET_NOTE)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            for who in ("alice", "bob"):
                hits = (await c.get("/library/search", params={"q": "zebra-banana-quartz plan"}, headers=hdr(who))).json()
                assert all("zebra" not in h["snippet"] for h in hits)
    finally:
        app.dependency_overrides.clear()


async def _chat(c, **body):
    r = await c.post("/chat", headers=hdr(), json={"message": "how does photosynthesis make glucose", **body})
    events, name = {}, None
    for line in r.text.splitlines():
        if line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: ") and name:
            events.setdefault(name, []).append(json.loads(line[6:]))
    return events


async def test_chat_uses_the_library_only_when_asked(pg_sessionmaker, tmp_path):
    await _seed_library(pg_sessionmaker)
    llm = FakeProvider("groq", "llama", tokens=["Plants make glucose from light [1]."])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm], chat_min_similarity=0.0) as c:
            off = await _chat(c)
            assert off["done"][0]["citations"] == []  # no documents and no library: general answer, nothing to cite
            on = await _chat(c, use_library=True)
            cite = on["done"][0]["citations"][0]
            assert cite["library"] is True and cite["title"] == "Photosynthesis"
            assert cite["url"] == "https://en.wikipedia.org/wiki/Photosynthesis" and cite["license"] == "CC BY-SA 4.0"
    finally:
        app.dependency_overrides.clear()
