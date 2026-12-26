import io

from httpx import ASGITransport, AsyncClient

from app.config import Settings, get_settings
from app.db import get_session
from app.main import app
from tests.conftest import SECRET, make_token


def hdr(user="alice"):
    return {"Authorization": f"Bearer {make_token(user)}"}


async def make_client(pg_sessionmaker, tmp_path):
    async def _session():
        async with pg_sessionmaker() as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, upload_dir=str(tmp_path), ingestion_mode="off")
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _file(name: str, content: str, content_type: str = "text/csv"):
    return {"file": (name, io.BytesIO(content.encode()), content_type)}


async def test_import_csv(pg_sessionmaker, tmp_path):
    async with await make_client(pg_sessionmaker, tmp_path) as c:
        r = await c.post("/flashcards/decks/import", headers=hdr(),
                         files=_file("biology.csv", "What is DNA?,Deoxyribonucleic acid\nWhat is RNA?,Ribonucleic acid"))
    app.dependency_overrides.clear()
    assert r.status_code == 201
    body = r.json()
    assert body["title"] == "biology"
    assert body["count"] == 2


async def test_import_tsv(pg_sessionmaker, tmp_path):
    async with await make_client(pg_sessionmaker, tmp_path) as c:
        r = await c.post("/flashcards/decks/import", headers=hdr(),
                         files=_file("history.tsv", "front\tback\ttopic\nWhen WW2?\t1939-1945\tHistory"))
    app.dependency_overrides.clear()
    assert r.status_code == 201
    body = r.json()
    assert body["title"] == "history"
    assert body["count"] == 1


async def test_import_header_detection(pg_sessionmaker, tmp_path):
    csv_with_header = "Front,Back\nQ1,A1\nQ2,A2"
    csv_without_header = "Q1,A1\nQ2,A2"
    async with await make_client(pg_sessionmaker, tmp_path) as c:
        r1 = await c.post("/flashcards/decks/import", headers=hdr(),
                          files=_file("h.csv", csv_with_header))
        r2 = await c.post("/flashcards/decks/import", headers=hdr("bob"),
                          files=_file("nh.csv", csv_without_header))
    app.dependency_overrides.clear()
    assert r1.json()["count"] == 2
    assert r2.json()["count"] == 2


async def test_import_empty_file(pg_sessionmaker, tmp_path):
    async with await make_client(pg_sessionmaker, tmp_path) as c:
        r = await c.post("/flashcards/decks/import", headers=hdr(),
                         files=_file("empty.csv", ""))
    app.dependency_overrides.clear()
    assert r.status_code == 422


async def test_import_too_many_cards(pg_sessionmaker, tmp_path):
    rows = "\n".join(f"Q{i},A{i}" for i in range(501))
    async with await make_client(pg_sessionmaker, tmp_path) as c:
        r = await c.post("/flashcards/decks/import", headers=hdr(),
                         files=_file("big.csv", rows))
    app.dependency_overrides.clear()
    assert r.status_code == 422
    assert "500" in r.json()["detail"]


async def test_import_card_cap(pg_sessionmaker, tmp_path):
    rows = "\n".join(f"Q{i},A{i}" for i in range(100))
    async with await make_client(pg_sessionmaker, tmp_path) as c:
        # fill up with multiple imports
        for _ in range(50):
            r = await c.post("/flashcards/decks/import", headers=hdr(),
                             files=_file("batch.csv", rows))
            assert r.status_code == 201
        # next import should hit the 5000 cap
        r = await c.post("/flashcards/decks/import", headers=hdr(),
                         files=_file("overflow.csv", rows))
    app.dependency_overrides.clear()
    assert r.status_code == 402


async def test_import_without_a_delimiter_is_a_clear_error(pg_sessionmaker, tmp_path):
    async with await make_client(pg_sessionmaker, tmp_path) as c:
        r = await c.post("/flashcards/decks/import", headers=hdr(),
                         files=_file("words.csv", "photosynthesis\nmitosis\n"))
    app.dependency_overrides.clear()
    assert r.status_code == 422
