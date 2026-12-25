from app.main import app
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_quiz import add_doc


async def patch(c, doc, subject, user="alice"):
    return await c.patch(f"/documents/{doc}", headers=hdr(user), json={"subject": subject})


async def test_label_a_document_with_a_subject_tidied_and_listed(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            first = (await c.get("/documents", headers=hdr())).json()[0]
            r = await patch(c, "d1", "  Cell\t  Biology \n")
            listed = (await c.get("/documents", headers=hdr())).json()[0]
            cleared = await patch(c, "d1", "   ")
            again = await patch(c, "d1", "Chemistry")
            nulled = await c.patch("/documents/d1", headers=hdr(), json={"subject": None})
    finally:
        app.dependency_overrides.clear()
    assert first["subject"] is None
    assert r.status_code == 200 and r.json()["subject"] == "Cell Biology" and listed["subject"] == "Cell Biology"
    assert cleared.json()["subject"] is None and again.json()["subject"] == "Chemistry" and nulled.json()["subject"] is None


async def test_subject_rules_and_ownership(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            too_long = await patch(c, "d1", "x" * 41)
            way_too_long = await patch(c, "d1", "x" * 500)
            exactly = await patch(c, "d1", "x" * 40)
            foreign = await patch(c, "d1", "Mine now", user="mallory")
            missing = await patch(c, "nope", "A")
            unchanged = (await c.get("/documents", headers=hdr())).json()[0]
    finally:
        app.dependency_overrides.clear()
    assert too_long.status_code == 422 and way_too_long.status_code == 422 and exactly.status_code == 200
    assert foreign.status_code == 404 and missing.status_code == 404
    assert unchanged["subject"] == "x" * 40  # a refused change from another student did nothing


async def test_subject_is_in_the_data_export(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            await patch(c, "d1", "Biology")
            d = (await c.get("/me/export", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert d["documents"][0]["subject"] == "Biology"
