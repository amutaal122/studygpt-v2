from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.config import Settings, get_settings
from app.db import get_session
from app.ingestion.embedder import HashEmbedder
from app.ingestion.service import ingest_document
from app.main import app
from app.models import Document, UsageLedger, User
from app.routers.search import get_query_embedder
from tests.conftest import SECRET, make_token

EMB = HashEmbedder(1024)


async def _ingest(maker, tmp_path, user_id, doc_id, text, status_ready=True):
    f = tmp_path / f"{doc_id}.txt"
    f.write_text(text, encoding="utf-8")
    async with maker() as s:
        if await s.get(User, user_id) is None:
            s.add(User(id=user_id, plan_code="free"))
            await s.flush()
        s.add(Document(id=doc_id, user_id=user_id, filename=f"{doc_id}.txt", extension="txt",
                       size_bytes=1, sha256=doc_id.ljust(64, "0"), storage_path=str(f)))
        await s.commit()
        if status_ready:
            await ingest_document(s, doc_id, EMB, max_chars=80)


async def _client(pg_sessionmaker, tmp_path):
    async def _session():
        async with pg_sessionmaker() as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, upload_dir=str(tmp_path), ingestion_mode="off")
    app.dependency_overrides[get_query_embedder] = lambda: EMB
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_search_is_scoped_to_user_and_ready_documents(pg_sessionmaker, tmp_path):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1",
                  "Photosynthesis converts sunlight into glucose.\n\nMitochondria produce ATP for the cell.")
    await _ingest(pg_sessionmaker, tmp_path, "bob", "b1", "Photosynthesis secrets belonging to Bob only.")
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a2", "Photosynthesis in a document still processing.",
                  status_ready=False)
    try:
        async with await _client(pg_sessionmaker, tmp_path) as c:
            h = {"Authorization": f"Bearer {make_token('alice')}"}
            r = await c.get("/search", params={"q": "photosynthesis sunlight"}, headers=h)
    finally:
        app.dependency_overrides.clear()

    assert r.status_code == 200
    body = r.json()
    assert body["hits"], body
    docs = {hit["document_id"] for hit in body["hits"]}
    assert docs == {"a1"}  # not bob's (other user), not a2 (still pending)
    assert "Photosynthesis" in body["hits"][0]["text"]
    assert body["hits"][0]["filename"] == "a1.txt"
    assert body["top_similarity"] is not None and body["top_similarity"] > 0


async def test_search_filters_by_document_and_hybrid_marks_sources(pg_sessionmaker, tmp_path):
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", "Ribosomes synthesize proteins.")
    await _ingest(pg_sessionmaker, tmp_path, "alice", "a2", "Ribosomes appear in a second document too.")
    try:
        async with await _client(pg_sessionmaker, tmp_path) as c:
            h = {"Authorization": f"Bearer {make_token('alice')}"}
            both = (await c.get("/search", params={"q": "ribosomes"}, headers=h)).json()
            only = (await c.get("/search", params={"q": "ribosomes", "document_id": "a2"}, headers=h)).json()
    finally:
        app.dependency_overrides.clear()

    assert {x["document_id"] for x in both["hits"]} == {"a1", "a2"}
    assert {x["document_id"] for x in only["hits"]} == {"a2"}
    assert {"vector", "fulltext"} <= set(both["hits"][0]["matched_by"])  # keyword AND semantic agree


async def test_search_counts_as_usage_and_returns_empty_for_no_documents(pg_sessionmaker, tmp_path):
    try:
        async with await _client(pg_sessionmaker, tmp_path) as c:
            h = {"Authorization": f"Bearer {make_token('newbie')}"}
            r = await c.get("/search", params={"q": "anything"}, headers=h)
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200
    assert r.json() == {"query": "anything", "top_similarity": None, "hits": []}
    async with pg_sessionmaker() as s:
        n = (await s.execute(select(func.count(UsageLedger.id)).where(
            UsageLedger.user_id == "newbie", UsageLedger.feature == "search"))).scalar_one()
    assert n == 1


async def test_vectors_from_another_embedder_are_never_compared(pg_sessionmaker, tmp_path):
    from app.retrieval import hybrid_search

    class Other(HashEmbedder):
        name = "other-model"

    await _ingest(pg_sessionmaker, tmp_path, "alice", "a1", "Photosynthesis converts sunlight into glucose.")
    async with pg_sessionmaker() as s:
        assert (await s.get(Document, "a1")).embedder == "hash"  # ingest records the model
        same = await hybrid_search(s, "alice", "photosynthesis", EMB)
        other = await hybrid_search(s, "alice", "photosynthesis", Other(1024))
    assert same.top_similarity is not None and "vector" in same.hits[0].matched_by
    # Different model: no vector hits at all, but keyword search still finds the document.
    assert other.top_similarity is None and other.hits and other.hits[0].matched_by == ["fulltext"]
