"""Integration tests for custom quiz creation endpoints."""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.models import User


@pytest_asyncio.fixture
async def client(pg_sessionmaker):
    """Authenticated test client with a seeded user."""
    async with pg_sessionmaker() as s:
        s.add(User(id="test-user", email="test@example.com", plan_code="free"))
        await s.commit()

    from app.db import get_session
    from app.main import app

    async def _override():
        async with pg_sessionmaker() as s:
            yield s

    app.dependency_overrides[get_session] = _override

    from app.auth import get_current_user

    async def _user():
        async with pg_sessionmaker() as s:
            return await s.get(User, "test-user")

    app.dependency_overrides[get_current_user] = _user

    transport = ASGITransport(app=app)  # type: ignore[arg-type]
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


VALID_QUIZ = {
    "title": "My Custom Quiz",
    "questions": [
        {"text": "What is 2+2?", "type": "mcq", "choices": ["3", "4", "5"], "correct_answer": "4", "topic": "Math"},
        {"text": "The sky is blue.", "type": "true_false", "choices": None, "correct_answer": "true", "topic": None},
        {"text": "Name the capital of France.", "type": "short_answer", "choices": None, "correct_answer": "Paris", "topic": "Geography"},
    ],
}


@pytest.mark.asyncio
async def test_create_custom_quiz(client: AsyncClient):
    res = await client.post("/quizzes/custom", json=VALID_QUIZ)
    assert res.status_code == 201
    data = res.json()
    assert data["title"] == "My Custom Quiz"
    assert data["is_custom"] is True
    assert data["count"] == 3
    assert len(data["questions"]) == 3
    assert data["questions"][0]["type"] == "mcq"
    assert data["questions"][1]["type"] == "tf"
    assert data["questions"][2]["type"] == "short"


@pytest.mark.asyncio
async def test_list_custom_only(client: AsyncClient):
    await client.post("/quizzes/custom", json=VALID_QUIZ)
    res = await client.get("/quizzes/custom")
    assert res.status_code == 200
    items = res.json()
    assert len(items) >= 1
    assert all(q["is_custom"] for q in items)


@pytest.mark.asyncio
async def test_update_custom_quiz(client: AsyncClient):
    create = await client.post("/quizzes/custom", json=VALID_QUIZ)
    quiz_id = create.json()["id"]

    updated = {
        "title": "Updated Quiz",
        "questions": [{"text": "New Q", "type": "true_false", "choices": None, "correct_answer": "false", "topic": None}],
    }
    res = await client.put(f"/quizzes/custom/{quiz_id}", json=updated)
    assert res.status_code == 200
    data = res.json()
    assert data["title"] == "Updated Quiz"
    assert data["count"] == 1


@pytest.mark.asyncio
async def test_validation_no_title(client: AsyncClient):
    body = {**VALID_QUIZ, "title": ""}
    res = await client.post("/quizzes/custom", json=body)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_validation_mcq_without_choices(client: AsyncClient):
    body = {
        "title": "Bad Quiz",
        "questions": [{"text": "Q?", "type": "mcq", "choices": None, "correct_answer": "A", "topic": None}],
    }
    res = await client.post("/quizzes/custom", json=body)
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_validation_answer_not_in_choices(client: AsyncClient):
    body = {
        "title": "Bad Quiz",
        "questions": [{"text": "Q?", "type": "mcq", "choices": ["A", "B"], "correct_answer": "C", "topic": None}],
    }
    res = await client.post("/quizzes/custom", json=body)
    assert res.status_code == 422
