"""Real queue path: Redis broker -> Celery worker process -> Postgres. Skipped if Redis is down."""

import asyncio
import os
import socket
import subprocess
import sys

import pytest
from sqlalchemy import select

from app.models import Chunk, Document, User
from tests.conftest import SECRET
from tests.integration.conftest import BACKEND, TEST_URL


def _redis_up() -> bool:
    try:
        with socket.create_connection(("localhost", 6379), timeout=1):
            return True
    except OSError:
        return False


@pytest.mark.skipif(not _redis_up(), reason="Redis not reachable; run `docker compose up -d redis`")
async def test_worker_processes_enqueued_document(pg_sessionmaker, tmp_path):
    f = tmp_path / "queued.txt"
    f.write_text("Enzymes lower activation energy.\n\nDNA stores genetic information.", encoding="utf-8")
    async with pg_sessionmaker() as s:
        s.add(User(id="w1", plan_code="free"))
        await s.flush()
        s.add(Document(id="wd1", user_id="w1", filename="queued.txt", extension="txt", size_bytes=1,
                       sha256="d" * 64, storage_path=str(f)))
        await s.commit()

    env = {**os.environ, "STUDYGPT_DATABASE_URL": TEST_URL, "STUDYGPT_JWT_SECRET": SECRET,
           "STUDYGPT_EMBEDDER_BACKEND": "hash"}
    worker = subprocess.Popen(
        [sys.executable, "-m", "celery", "-A", "app.tasks", "worker", "--pool=solo", "-l", "warning"],
        cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        from app.tasks import enqueue_ingestion

        enqueue_ingestion("wd1")
        status = None
        for _ in range(60):  # up to ~60s for worker boot + task
            await asyncio.sleep(1)
            try:
                async with pg_sessionmaker() as s:
                    status = (await s.get(Document, "wd1")).status
            except ConnectionError:  # Docker Desktop drops the odd connection when the machine is short on memory
                continue
            if status in ("ready", "failed"):
                break
        async with pg_sessionmaker() as s:
            doc = await s.get(Document, "wd1")
            n_chunks = len((await s.execute(select(Chunk).where(Chunk.document_id == "wd1"))).scalars().all())
        assert doc.status == "ready", f"status={doc.status} error={doc.error} worker_alive={worker.poll() is None}"
        assert n_chunks == 1
    finally:
        worker.terminate()  # only the worker this test started
        try:
            worker.wait(timeout=15)
        except subprocess.TimeoutExpired:
            worker.kill()
