from datetime import timedelta

from sqlalchemy import select

from app.main import app
from app.models import UsageLedger
from app.routers import plans as plans_mod
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_quiz import add_doc

TOPICS = '{"topics": [{"name": "Mitochondria and ATP", "weight": 5}, {"name": "Ribosomes", "weight": 2}, {"name": "Nucleus", "weight": 3}]}'


def exam_in(days):
    return (plans_mod._today() + timedelta(days=days)).isoformat()


async def test_plan_from_documents_uses_one_model_call_and_tracks_progress(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    llm = ScriptedProvider([TOPICS])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            r = await c.post("/plans", headers=hdr(), json={"title": "  Bio   final ", "exam_date": exam_in(10)})
            plan = r.json()
            tid = plan["days"][0]["tasks"][0]["id"]
            done = await c.patch(f"/plans/{plan['id']}/tasks/{tid}", headers=hdr(), json={"done": True})
            undone = await c.patch(f"/plans/{plan['id']}/tasks/{tid}", headers=hdr(), json={"done": False})
            again = await c.patch(f"/plans/{plan['id']}/tasks/{tid}", headers=hdr(), json={"done": True})
            missing = await c.patch(f"/plans/{plan['id']}/tasks/nope", headers=hdr(), json={"done": True})
            listed = (await c.get("/plans", headers=hdr())).json()
            fetched = (await c.get(f"/plans/{plan['id']}", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201 and plan["title"] == "Bio final" and plan["days_left"] == 10 and len(plan["days"]) == 10
    assert [t["name"] for t in plan["topics"]] == ["Mitochondria and ATP", "Ribosomes", "Nucleus"]
    assert '<source id="1"' in llm.prompts[0][0]["content"] and llm.calls == 1
    assert done.json()["progress"]["done"] == 1 and undone.json()["progress"]["done"] == 0
    assert again.json()["progress"]["done"] == 1 and missing.status_code == 404
    assert listed[0]["progress"] == fetched["progress"] and "days" not in listed[0] and fetched["days"][0]["tasks"][0]["done"]
    async with pg_sessionmaker() as s:
        led = (await s.execute(select(UsageLedger).where(UsageLedger.feature == "plan"))).scalars().all()
    assert len(led) == 1


async def test_own_topics_cost_no_tokens_and_validation_is_enforced(pg_sessionmaker, tmp_path):
    llm = ScriptedProvider([TOPICS])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm]) as c:
            ok = await c.post("/plans", headers=hdr(), json={"exam_date": exam_in(5), "topics": ["Algebra", "Geometry"]})
            past = await c.post("/plans", headers=hdr(), json={"exam_date": exam_in(0), "topics": ["A"]})
            far = await c.post("/plans", headers=hdr(), json={"exam_date": exam_in(400), "topics": ["A"]})
            short = await c.post("/plans", headers=hdr(), json={"exam_date": exam_in(5), "topics": ["A"], "minutes_per_day": 5})
            nothing = await c.post("/plans", headers=hdr(), json={"exam_date": exam_in(5)})  # no topics, no documents
    finally:
        app.dependency_overrides.clear()
    assert ok.status_code == 201 and llm.calls == 0
    assert (past.status_code, far.status_code, short.status_code, nothing.status_code) == (422, 422, 422, 422)


async def test_plans_are_owner_only_and_deletable(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            pid = (await c.post("/plans", headers=hdr(), json={"exam_date": exam_in(4), "topics": ["A"]})).json()["id"]
            foreign = [await c.get(f"/plans/{pid}", headers=hdr("mallory")),
                       await c.delete(f"/plans/{pid}", headers=hdr("mallory")),
                       await c.patch(f"/plans/{pid}/tasks/0-0", headers=hdr("mallory"), json={"done": True})]
            theirs = (await c.get("/plans", headers=hdr("mallory"))).json()
            anon = await c.get("/plans")
            gone = await c.delete(f"/plans/{pid}", headers=hdr())
            after = await c.get(f"/plans/{pid}", headers=hdr())
    finally:
        app.dependency_overrides.clear()
    assert [r.status_code for r in foreign] == [404] * 3 and theirs == [] and anon.status_code == 401
    assert gone.status_code == 204 and after.status_code == 404


async def test_unusable_model_output_is_a_clear_error_not_an_empty_plan(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [ScriptedProvider(["sorry, I cannot"])]) as c:
            r = await c.post("/plans", headers=hdr(), json={"exam_date": exam_in(7)})
            listed = (await c.get("/plans", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 502 and listed == []


async def test_plan_keeps_only_the_students_own_documents_once(pg_sessionmaker, tmp_path):
    await add_doc(pg_sessionmaker, tmp_path)
    await add_doc(pg_sessionmaker, tmp_path, user_id="bob", doc_id="d2")
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.post("/plans", headers=hdr(), json={
                "exam_date": exam_in(5), "topics": ["A"], "document_ids": ["d1", "d2", "nope", "d1"]})
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201 and r.json()["document_ids"] == ["d1"]
