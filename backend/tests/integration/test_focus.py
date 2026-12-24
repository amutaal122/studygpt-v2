from app.main import app
from tests.integration.test_chat import hdr, make_client


async def test_log_session_and_stats_and_history(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.post("/focus", headers=hdr(), json={"minutes": 25, "label": "Pomodoro 1"})
            r2 = await c.post("/focus", headers=hdr(), json={"minutes": 50, "label": "Deep work"})
            stats = (await c.get("/focus/stats", headers=hdr())).json()
            hist = (await c.get("/focus/history", headers=hdr())).json()
            anon = await c.get("/focus/stats")
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 201 and r.json()["minutes"] == 25 and r.json()["label"] == "Pomodoro 1"
    assert r2.status_code == 201
    assert stats["today_minutes"] == 75 and stats["week"]["sessions"] == 2 and stats["week"]["minutes"] == 75
    assert len(hist) == 2 and hist[0]["label"] == "Deep work"  # most recent first
    assert anon.status_code == 401


async def test_session_with_plan_reference(pg_sessionmaker, tmp_path):
    from datetime import timedelta
    from app.routers import plans as plans_mod
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            exam = (plans_mod._today() + timedelta(days=5)).isoformat()
            plan = (await c.post("/plans", headers=hdr(), json={"exam_date": exam, "topics": ["Algebra"]})).json()
            ok = await c.post("/focus", headers=hdr(), json={"minutes": 25, "plan_id": plan["id"], "task_id": "0-0"})
            bad = await c.post("/focus", headers=hdr(), json={"minutes": 25, "plan_id": "nope"})
            foreign = await c.post("/focus", headers=hdr("mallory"), json={"minutes": 25, "plan_id": plan["id"]})
    finally:
        app.dependency_overrides.clear()
    assert ok.status_code == 201 and ok.json()["plan_id"] == plan["id"]
    assert bad.status_code == 404 and foreign.status_code == 404


async def test_validation_rejects_bad_input(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            zero = await c.post("/focus", headers=hdr(), json={"minutes": 0})
            big = await c.post("/focus", headers=hdr(), json={"minutes": 999})
    finally:
        app.dependency_overrides.clear()
    assert zero.status_code == 422 and big.status_code == 422
