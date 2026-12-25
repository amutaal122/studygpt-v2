from datetime import datetime, timedelta, timezone

from app.main import app
from tests.integration.test_chat import hdr, make_client


def _ts(dt: datetime) -> str:
    return dt.isoformat()


async def test_create_session_and_get_stats(pg_sessionmaker, tmp_path):
    now = datetime.now(timezone.utc)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.post("/study-sessions", headers=hdr(), json={
                "activity_type": "quiz",
                "started_at": _ts(now - timedelta(hours=1)),
                "duration_seconds": 1800,
                "metadata": {"quiz_id": "abc"},
            })
            assert r.status_code == 201
            body = r.json()
            assert body["activity_type"] == "quiz"
            assert body["duration_seconds"] == 1800
            assert body["metadata"] == {"quiz_id": "abc"}

            r2 = await c.post("/study-sessions", headers=hdr(), json={
                "activity_type": "flashcards",
                "started_at": _ts(now - timedelta(minutes=30)),
                "duration_seconds": 600,
            })
            assert r2.status_code == 201

            stats = (await c.get("/study-sessions/stats", headers=hdr())).json()
            assert stats["today_minutes"] == 40  # 1800+600=2400s = 40min
            assert stats["week_minutes"] == 40
            assert stats["streak_days"] == 1
            assert stats["by_activity"]["quiz"] == 30
            assert stats["by_activity"]["flashcards"] == 10
            assert len(stats["daily_breakdown"]) == 7
    finally:
        app.dependency_overrides.clear()


async def test_stats_shape_empty(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            stats = (await c.get("/study-sessions/stats", headers=hdr())).json()
            assert stats["today_minutes"] == 0
            assert stats["week_minutes"] == 0
            assert stats["streak_days"] == 0
            assert stats["by_activity"] == {}
            assert len(stats["daily_breakdown"]) == 7
            assert all(d["minutes"] == 0 for d in stats["daily_breakdown"])
    finally:
        app.dependency_overrides.clear()


async def test_streak_calculation(pg_sessionmaker, tmp_path):
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=1, minute=0, second=0, microsecond=0)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            for days_ago in [0, 1, 2]:
                await c.post("/study-sessions", headers=hdr(), json={
                    "activity_type": "notes",
                    "started_at": _ts(today_start - timedelta(days=days_ago)),
                    "duration_seconds": 300,
                })
            stats = (await c.get("/study-sessions/stats", headers=hdr())).json()
            assert stats["streak_days"] == 3
    finally:
        app.dependency_overrides.clear()


async def test_auth_required(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            assert (await c.get("/study-sessions/stats")).status_code == 401
            assert (await c.post("/study-sessions", json={
                "activity_type": "quiz", "started_at": "2024-01-01T00:00:00Z", "duration_seconds": 60,
            })).status_code == 401
    finally:
        app.dependency_overrides.clear()


async def test_short_session_is_not_rounded_away(pg_sessionmaker, tmp_path):
    now = datetime.now(timezone.utc)
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.post("/study-sessions", headers=hdr(), json={
                "activity_type": "flashcards",
                "started_at": _ts(now - timedelta(seconds=30)),
                "duration_seconds": 30,
            })
            assert r.status_code == 201
            stats = (await c.get("/study-sessions/stats", headers=hdr())).json()
            assert stats["today_minutes"] == 0.5
            assert stats["by_activity"]["flashcards"] == 0.5
            assert stats["daily_breakdown"][-1]["minutes"] == 0.5
    finally:
        app.dependency_overrides.clear()
