from app.main import app
from app.models import Highlight
from tests.integration.test_chat import hdr, make_client


async def _make_doc(c, user="alice"):
    """Upload a tiny document so we have a document_id to highlight against."""
    r = await c.post("/documents", headers=hdr(user), files={"file": ("test.txt", b"Hello world", "text/plain")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_highlight_crud_and_export(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            doc_id = await _make_doc(c)

            # Create
            r1 = await c.post("/highlights", headers=hdr(), json={
                "document_id": doc_id, "text": "Hello world", "color": "green", "note": "Important", "page_or_chunk": 1,
            })
            assert r1.status_code == 201
            h1 = r1.json()
            assert h1["text"] == "Hello world" and h1["color"] == "green" and h1["note"] == "Important"

            r2 = await c.post("/highlights", headers=hdr(), json={
                "document_id": doc_id, "text": "Second highlight",
            })
            assert r2.status_code == 201
            h2 = r2.json()
            assert h2["color"] == "yellow"  # default

            # List by document
            listed = (await c.get(f"/highlights?document_id={doc_id}", headers=hdr())).json()
            assert len(listed) == 2
            assert listed[0]["id"] == h1["id"]  # page_or_chunk=1 sorts first

            # List all
            all_hl = (await c.get("/highlights", headers=hdr())).json()
            assert len(all_hl) == 2

            # Update note
            patched = await c.patch(f"/highlights/{h1['id']}", headers=hdr(), json={"note": "Updated note", "color": "blue"})
            assert patched.status_code == 200
            assert patched.json()["note"] == "Updated note" and patched.json()["color"] == "blue"

            # Foreign user can't see
            foreign = await c.get(f"/highlights?document_id={doc_id}", headers=hdr("mallory"))
            assert foreign.json() == []

            # Export
            export = (await c.get("/highlights/export", headers=hdr())).json()
            assert "## test.txt" in export["markdown"]
            assert "Hello world" in export["markdown"]

            # Delete
            deleted = await c.delete(f"/highlights/{h1['id']}", headers=hdr())
            assert deleted.status_code == 204
            after = (await c.get("/highlights", headers=hdr())).json()
            assert len(after) == 1

            # Anon
            anon = await c.get("/highlights")
            assert anon.status_code == 401
    finally:
        app.dependency_overrides.clear()
