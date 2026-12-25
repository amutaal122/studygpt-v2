"""Integration tests against a real Postgres + pgvector (docker compose up -d db redis).

Skipped automatically when Postgres is unreachable. Uses a throwaway database `studygpt_test`,
never the dev database.
"""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

ADMIN_DSN = os.environ.get("STUDYGPT_TEST_ADMIN_DSN", "postgresql://studygpt:studygpt@localhost:5432/postgres")
TEST_DB = os.environ.get("STUDYGPT_TEST_DB", "studygpt_test")  # one per process when running in parallel
assert TEST_DB.startswith("studygpt_test") and TEST_DB.isidentifier(), "refusing to drop a non-test database"
TEST_URL = f"postgresql+asyncpg://studygpt:studygpt@localhost:5432/{TEST_DB}"
BACKEND = Path(__file__).resolve().parents[2]


async def _connect(dsn: str, **kw) -> asyncpg.Connection:
    """Docker Desktop on Windows drops some new connections when memory is short. Retry only opening one:
    an error on an open connection still fails the test."""
    for attempt in range(5):
        try:
            return await asyncpg.connect(dsn, **kw)
        except ConnectionResetError:
            if attempt == 4:
                raise
            await asyncio.sleep(0.5 * (attempt + 1))
    raise AssertionError("unreachable")


async def _recreate_db() -> None:
    conn = await _connect(ADMIN_DSN, timeout=20)
    try:
        await conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        await conn.execute(f"CREATE DATABASE {TEST_DB}")
    finally:
        await conn.close()


def alembic(*args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "STUDYGPT_DATABASE_URL": TEST_URL}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=BACKEND, env=env,
                          capture_output=True, text=True, timeout=120)


@pytest.fixture(scope="session")
def pg_database():
    try:
        asyncio.run(_recreate_db())
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"Postgres not reachable ({e!s}); run `docker compose up -d db redis`")
    result = alembic("upgrade", "head")
    for _ in range(3):
        if "ConnectionResetError" not in result.stderr:
            break
        result = alembic("upgrade", "head")  # see _connect; migrations run in one transaction, so this is safe
    assert result.returncode == 0, result.stderr
    return TEST_URL


@pytest_asyncio.fixture
async def pg_sessionmaker(pg_database):
    engine = create_async_engine(pg_database, poolclass=NullPool,
                                 async_creator=lambda: _connect(pg_database.replace("+asyncpg", "")))
    maker = async_sessionmaker(engine, expire_on_commit=False)
    # clean tables between tests, keep schema
    async with engine.begin() as conn:
        await conn.exec_driver_sql("TRUNCATE chunks, documents, usage_ledger, subscriptions, users, plans, library_sources CASCADE")
    from app.seed import seed_plans

    async with maker() as s:
        await seed_plans(s)
    yield maker
    await engine.dispose()
