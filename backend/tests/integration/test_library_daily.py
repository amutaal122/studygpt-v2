import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from app.config import Settings
from app.ingestion.inline import InlineIngestion
from app.library import daily
from app.library.daily import DailyRefresh, enabled, is_due
from app.library.sources import SOURCES
from app.models import LibrarySource
from tests.conftest import SECRET

THREE = SOURCES[:3]
A, B, C = (s.slug for s in THREE)


def cfg(**kw):
    return Settings(jwt_secret=SECRET, embedder_backend="hash", ingestion_mode="inline", **kw)


class FakeFetch:
    def __init__(self, fail=()):
        self.fail, self.calls = set(fail), []

    async def __call__(self, src):
        self.calls.append(src.slug)
        if src.slug in self.fail:
            raise RuntimeError("down")
        return f"{src.title} is a subject students study in school."


def job(maker, fetch, **kw):
    return DailyRefresh(maker, cfg(), fetch=fetch, sources=THREE, **{"start_delay_s": 0, "check_every_s": 0.01, **kw})


async def until(condition):
    for _ in range(200):
        if await condition():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("timed out")


async def due(maker):
    async with maker() as s:
        return await is_due(s, THREE)


async def seed(maker, **state):
    """slug -> (hours since the last fetch or None, error or None)"""
    async with maker() as s:
        await daily.refresh_all(s, daily.get_embedder("hash", "x", 1024), FakeFetch(), THREE)
        for slug, (hours, error) in state.items():
            at = None if hours is None else datetime.now(timezone.utc) - timedelta(hours=hours)
            await s.execute(update(LibrarySource).where(LibrarySource.slug == slug).values(fetched_at=at, error=error))
        await s.commit()


async def test_runs_once_when_never_run_then_again_when_a_day_old(pg_sessionmaker):
    fetch = FakeFetch()
    d = job(pg_sessionmaker, fetch)
    d.start()
    try:
        async def fresh():
            return not await due(pg_sessionmaker)
        await until(fresh)
        await asyncio.sleep(0.3)  # many checks later
        assert fetch.calls == [A, B, C]

        async with pg_sessionmaker() as s:
            await s.execute(update(LibrarySource).values(fetched_at=datetime.now(timezone.utc) - timedelta(hours=25)))
            await s.commit()

        async def ran_again():
            return len(fetch.calls) >= 6
        await until(ran_again)
        await until(fresh)
        assert fetch.calls == [A, B, C] * 2
    finally:
        await d.stop()


async def test_a_source_that_always_fails_causes_no_loop_and_no_run_on_restart(pg_sessionmaker):
    fetch = FakeFetch(fail={B})
    for _ in range(2):  # the second one is a restart
        d = job(pg_sessionmaker, fetch)
        d.start()

        async def fresh():
            return not await due(pg_sessionmaker)
        await until(fresh)
        await asyncio.sleep(0.3)
        await d.stop()
    assert fetch.calls == [A, B, C]


@pytest.mark.parametrize("state, expected", [
    ({}, False),
    ({A: (None, "FetchError: no contact")}, False),            # never worked, had its turn
    ({A: (90, "FetchError: gone")}, False),                    # worked once, had its turn
    ({A: (90, "FetchError: gone"), B: (25, None)}, True),      # a failure does not hide a stale one
    ({B: (None, None)}, True),                                 # the last run was cut short
    ({A: (25, "x"), B: (25, "x"), C: (25, "x")}, True),        # everything failed: no internet, try again
    ({A: (None, "x"), B: (23, None), C: (23, None)}, False),
])
async def test_when_a_refresh_is_due(pg_sessionmaker, state, expected):
    await seed(pg_sessionmaker, **state)
    assert await due(pg_sessionmaker) is expected


async def test_a_new_source_in_the_list_is_due(pg_sessionmaker):
    await seed(pg_sessionmaker)
    async with pg_sessionmaker() as s:
        assert await is_due(s, SOURCES[:4])


async def test_survives_a_crash_and_tries_again(pg_sessionmaker, monkeypatch):
    real, tries = daily.refresh_all, []

    async def flaky(*args):
        tries.append(1)
        if len(tries) == 1:
            raise ConnectionResetError("dropped")
        return await real(*args)

    monkeypatch.setattr(daily, "refresh_all", flaky)
    d = job(pg_sessionmaker, FakeFetch())
    d.start()
    try:
        async def fresh():
            return not await due(pg_sessionmaker)
        await until(fresh)
        assert len(tries) == 2
    finally:
        await d.stop()


async def test_stops_cleanly_in_the_middle_of_a_run_and_finishes_later(pg_sessionmaker):
    reached = asyncio.Event()

    async def hangs_on_second(src):
        if src.slug == B:
            reached.set()
            await asyncio.Event().wait()
        return f"{src.title} is a subject students study in school."

    d = job(pg_sessionmaker, hangs_on_second)
    d.start()
    await asyncio.wait_for(reached.wait(), 20)
    await asyncio.wait_for(d.stop(), 5)
    assert d._task.cancelled()
    async with pg_sessionmaker() as s:
        status = dict((await s.execute(select(LibrarySource.slug, LibrarySource.status))).all())
    assert status == {A: "ready", B: "pending", C: "pending"}
    assert await due(pg_sessionmaker)
    await job(pg_sessionmaker, FakeFetch()).stop()  # stopping one that never started is fine


async def test_waits_while_a_document_is_being_processed(pg_sessionmaker):
    lock = InlineIngestion(pg_sessionmaker, cfg()).embed_lock
    fetch = FakeFetch()
    d = DailyRefresh(pg_sessionmaker, cfg(), lock, fetch=fetch, sources=THREE, start_delay_s=0, check_every_s=0.01)

    async def fetched_one():
        return bool(fetch.calls)

    async def fresh():
        return not await due(pg_sessionmaker)

    async with lock:
        d.start()
        await until(fetched_one)
        await asyncio.sleep(0.2)
        assert fetch.calls == [A]  # fetched, waiting to embed
    try:
        await until(fresh)
    finally:
        await d.stop()


def test_enabled_only_inline_with_a_real_model_and_the_setting_on():
    base = dict(jwt_secret=SECRET, embedder_backend="sentence-transformers", ingestion_mode="inline",
                library_daily_refresh=True)
    assert enabled(Settings(**base))
    for change in ({"ingestion_mode": "celery"}, {"ingestion_mode": "off"}, {"library_daily_refresh": False},
                   {"embedder_backend": "hash"}):  # tests always use "hash", so a started app never fetches
        assert not enabled(Settings(**{**base, **change}))
