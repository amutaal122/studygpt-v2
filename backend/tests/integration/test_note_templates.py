from app.main import app
from tests.integration.test_chat import hdr, make_client


async def test_list_templates_returns_all_six(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.get("/notes/templates", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 200
    templates = r.json()
    assert len(templates) == 6
    ids = {t["id"] for t in templates}
    assert ids == {"cornell", "outline", "lecture", "study-guide", "comparison", "problem-solution"}
    for t in templates:
        assert all(k in t for k in ("id", "name", "description", "content"))
        assert len(t["content"]) > 0


async def test_create_note_from_template(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.post("/notes/from-template", headers=hdr(), json={"template_id": "cornell", "title": "Bio lecture"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201
    note = r.json()
    assert note["title"] == "Bio lecture"
    assert "Cornell Notes" in note["content"]
    assert "id" in note


async def test_invalid_template_id_returns_404(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.post("/notes/from-template", headers=hdr(), json={"template_id": "nonexistent", "title": "Test"})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 404


async def test_templates_require_auth(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.get("/notes/templates")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 401
