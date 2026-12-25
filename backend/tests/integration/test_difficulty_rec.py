"""Tests for GET /quizzes/difficulty-recommendation."""

import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Quiz, QuizAttempt, User
from tests.conftest import make_token


def _uid() -> str:
    return str(uuid.uuid4())


async def _create_user(session: AsyncSession, user_id: str) -> User:
    u = User(id=user_id, email=f"{user_id}@example.com", plan_code="free")
    session.add(u)
    await session.flush()
    return u


async def _add_attempt(session: AsyncSession, user: User, difficulty: str, score: int, graded: int) -> None:
    quiz = Quiz(id=_uid(), user_id=user.id, title="Test", difficulty=difficulty, requested=graded)
    session.add(quiz)
    await session.flush()
    attempt = QuizAttempt(id=_uid(), quiz_id=quiz.id, user_id=user.id, score=score, graded=graded, total=graded)
    session.add(attempt)
    await session.flush()


@pytest_asyncio.fixture
async def client(pg_sessionmaker):
    from app.db import get_session
    from app.main import app

    async def override():
        async with pg_sessionmaker() as s:
            yield s

    app.dependency_overrides[get_session] = override
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def user_token(pg_sessionmaker):
    """Create a user and return a valid auth header dict."""
    uid = _uid()
    async with pg_sessionmaker() as s:
        await _create_user(s, uid)
        await s.commit()

    token = make_token(sub=uid)
    return {"Authorization": f"Bearer {token}"}, uid


@pytest.mark.asyncio
async def test_empty_state_returns_easy(client, user_token):
    headers, _ = user_token
    res = await client.get("/quizzes/difficulty-recommendation", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["recommended"] == "easy"
    assert "by_difficulty" in data
    assert set(data["by_difficulty"].keys()) == {"easy", "medium", "hard"}


@pytest.mark.asyncio
async def test_high_scores_recommend_harder(client, user_token, pg_sessionmaker):
    headers, uid = user_token
    async with pg_sessionmaker() as s:
        user = await s.get(User, uid)
        for _ in range(3):
            await _add_attempt(s, user, "easy", score=9, graded=10)
        await s.commit()

    res = await client.get("/quizzes/difficulty-recommendation", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["recommended"] == "medium"
    assert data["by_difficulty"]["easy"]["avg_score"] == 90.0
    assert data["by_difficulty"]["easy"]["attempts"] == 3


@pytest.mark.asyncio
async def test_low_scores_recommend_easier(client, user_token, pg_sessionmaker):
    headers, uid = user_token
    async with pg_sessionmaker() as s:
        user = await s.get(User, uid)
        for _ in range(3):
            await _add_attempt(s, user, "medium", score=3, graded=10)
        await s.commit()

    res = await client.get("/quizzes/difficulty-recommendation", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["recommended"] == "easy"


@pytest.mark.asyncio
async def test_response_shape(client, user_token, pg_sessionmaker):
    headers, uid = user_token
    async with pg_sessionmaker() as s:
        user = await s.get(User, uid)
        await _add_attempt(s, user, "easy", score=7, graded=10)
        await s.commit()

    res = await client.get("/quizzes/difficulty-recommendation", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert "recommended" in data
    assert "reason" in data
    assert isinstance(data["reason"], str)
    bd = data["by_difficulty"]
    for level in ("easy", "medium", "hard"):
        assert level in bd
        assert "attempts" in bd[level]
        assert "avg_score" in bd[level]
        assert "trend" in bd[level]
