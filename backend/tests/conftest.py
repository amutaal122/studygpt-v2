import os
import time

os.environ.setdefault("STUDYGPT_JWT_SECRET", "test-secret-test-secret-1234567890")
# Hermetic tests: a developer's local .env must never give tests real LLM keys (env vars beat .env).
os.environ["STUDYGPT_EMBEDDER_BACKEND"] = "hash"  # tests never download models
os.environ["STUDYGPT_CHAT_CHECKER_ENABLED"] = "false"  # the checker's own tests turn it on
os.environ["STUDYGPT_STUDY_ONLY"] = "false"  # its own tests turn it on
os.environ["STUDYGPT_STUDENTS_ONLY"] = "false"  # the gate's own tests turn it on
os.environ["STUDYGPT_RATE_LIMIT_ENABLED"] = "false"  # rate-limit tests turn it on with their own limiter
for _k in ("GROQ", "GEMINI", "OPENROUTER"):
    os.environ[f"STUDYGPT_{_k}_API_KEY"] = ""
os.environ["STUDYGPT_OWN_MODEL_BASE_URL"] = ""  # nor a local model server

import jwt
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.db import get_session
from app.main import app
from app.models import Base
from app.seed import seed_plans

SECRET = os.environ["STUDYGPT_JWT_SECRET"]


@pytest_asyncio.fixture
async def sessionmaker():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool,
                                 connect_args={"check_same_thread": False})
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as s:
        await seed_plans(s)
    yield maker
    await engine.dispose()


@pytest_asyncio.fixture
async def client(sessionmaker, tmp_path):
    async def _session():
        async with sessionmaker() as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, upload_dir=str(tmp_path), ingestion_mode="off"
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


def make_token(sub: str = "user-1", exp_in: int = 3600, secret: str = SECRET, email: str | None = None, method: str = "otp") -> str:
    return jwt.encode(
        {"sub": sub, "aud": "authenticated", "exp": int(time.time()) + exp_in, "email": email or f"{sub}@example.com",
         "amr": [{"method": method, "timestamp": 0}]},
        secret, algorithm="HS256",
    )


@pytest.fixture
def auth():
    return {"Authorization": f"Bearer {make_token()}"}
