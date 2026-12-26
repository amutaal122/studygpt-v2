from datetime import datetime, timedelta

from app import studytime
from app.main import app
from app.models import Card, Deck, StudyPlan, StudySession
from tests.integration.test_chat import hdr, make_client


async def test_coach_and_heatmap(pg_sessionmaker, tmp_path):
    now = datetime.now(studytime.study_tz())
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    ago = lambda d: noon - timedelta(days=d)  # noqa: E731
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            assert (await c.get("/coach")).status_code == 401
            empty = (await c.get("/coach", headers=hdr())).json()
            assert empty["action"]["kind"] == "start" and empty["exam"] is None
            assert empty["goal"] == {"minutes": 30, "today_minutes": 0, "met": False, "streak_days": 0}
            await c.get("/coach", headers=hdr("bob"))

            async with pg_sessionmaker() as s:
                s.add_all([StudySession(user_id="alice", activity_type="focus", started_at=ago(d), duration_seconds=n)
                           for d, n in ((0, 600), (1, 1200), (2, 1200), (3, 60), (83, 120), (84, 9999))])
                s.add_all([Deck(id="d1", user_id="alice", title="D"), Deck(id="d2", user_id="bob", title="B")])
                await s.flush()
                due = [now - timedelta(days=5), now - timedelta(seconds=5), ago(-2), ago(-6), ago(-7)]
                s.add_all([Card(deck_id="d1", user_id="alice", ordinal=i, front="f", back="b", due_at=x) for i, x in enumerate(due)])
                s.add(Card(deck_id="d2", user_id="bob", ordinal=0, front="f", back="b", due_at=ago(5)))
                s.add(StudyPlan(id="p", user_id="alice", title="Finals", exam_date=now.date() + timedelta(days=5), minutes_per_day=30,
                                days=[{"date": now.date().isoformat(), "minutes": 30, "tasks": [
                                    {"id": "1", "kind": "read", "text": "Done one", "done": True},
                                    {"id": "2", "kind": "read", "text": "Read ch 2", "done": False}]}]))
                await s.commit()

            assert (await c.put("/coach/goal", headers=hdr(), json={"minutes": 4})).status_code == 422
            assert (await c.put("/coach/goal", headers=hdr(), json={"minutes": 20})).json() == {"minutes": 20}
            r = (await c.get("/coach", headers=hdr())).json()
            assert r["goal"] == {"minutes": 20, "today_minutes": 10, "met": False, "streak_days": 2}
            assert r["exam"] == {"plan_id": "p", "title": "Finals", "days_left": 5}
            assert r["action"]["title"] == "Read ch 2" and r["action"]["href"] == "/plans/p"
            assert [d["cards"] for d in r["forecast"]] == [2, 0, 1, 0, 0, 0, 1]

            async with pg_sessionmaker() as s:  # nearest exam has nothing open; the open task belongs to a far one
                p = await s.get(StudyPlan, "p")
                p.days = []
                s.add(StudyPlan(id="far", user_id="alice", title="Later", exam_date=now.date() + timedelta(days=60), minutes_per_day=30,
                                days=[{"date": now.date().isoformat(), "minutes": 30, "tasks": [
                                    {"id": "1", "kind": "read", "text": "Later task", "done": False}]}]))
                await s.commit()
            r = (await c.get("/coach", headers=hdr())).json()
            assert r["exam"]["title"] == "Finals" and r["action"]["kind"] == "review"

            st = (await c.get("/study-sessions/stats", headers=hdr())).json()
            assert len(st["heatmap"]) == 84 and st["heatmap"][-1]["minutes"] == 10 and st["heatmap"][0]["minutes"] == 2
            assert st["daily_breakdown"] == st["heatmap"][-7:] and st["streak_days"] == 4 and st["week_minutes"] == 51
            assert (await c.get("/coach", headers=hdr("bob"))).json()["goal"]["streak_days"] == 0
    finally:
        app.dependency_overrides.clear()
