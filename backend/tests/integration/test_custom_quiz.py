"""Integration tests for custom quiz creation endpoints."""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.llm.router import LLMRouter
from app.main import app
from app.models import Plan, QuizAnswer, User
from app.ratelimit import get_limiter
from app.routers.quizzes import get_gate_router
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import hdr, make_client
from tests.integration.test_useful import CountingLimiter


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


# ── Study-only check, edits and grading limits ──────────────────────

STUDY, OFF = '{"label": "study"}', '{"label": "off_topic"}'
SHORT = {"text": "Name the capital of France.", "type": "short_answer", "correct_answer": "Paris"}
TF = {"text": "The sky is blue.", "type": "true_false", "correct_answer": "true"}


def body(*qs):
    return {"title": "Mine", "questions": list(qs)}


def check_with(llm):
    app.dependency_overrides[get_gate_router] = lambda: LLMRouter([llm])


async def test_custom_questions_must_pass_the_study_check(pg_sessionmaker, tmp_path):
    llm = ScriptedProvider([OFF, STUDY, OFF])
    joke = {"text": "Tell me a joke about my friend", "type": "short_answer", "correct_answer": "a rude punchline"}
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm], study_only=True) as c:
            check_with(llm)
            refused = await c.post("/quizzes/custom", headers=hdr(), json=body(joke))
            none_saved = (await c.get("/quizzes/custom", headers=hdr())).json()
            qid = (await c.post("/quizzes/custom", headers=hdr(), json=body(SHORT))).json()["id"]
            edited = await c.put(f"/quizzes/custom/{qid}", headers=hdr(), json=body(SHORT, joke))
            kept = (await c.get(f"/quizzes/{qid}", headers=hdr())).json()
            same = await c.put(f"/quizzes/custom/{qid}", headers=hdr(), json=body(SHORT))  # nothing new to check
    finally:
        app.dependency_overrides.clear()
    assert refused.status_code == 422 and none_saved == []
    assert "rude punchline" in llm.prompts[0][1]["content"]  # the expected answer is checked too
    assert edited.status_code == 422 and kept["count"] == 1
    assert same.status_code == 200 and llm.calls == 3


async def test_custom_quiz_is_not_saved_when_the_check_fails(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [], study_only=True) as c:
            check_with(ScriptedProvider(["?"]))
            r = await c.post("/quizzes/custom", headers=hdr(), json=body(SHORT))
            saved = (await c.get("/quizzes/custom", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert r.status_code == 503 and saved == []


async def test_editing_keeps_answers_and_bookmarks_of_unchanged_questions(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            made = (await c.post("/quizzes/custom", headers=hdr(), json=body(TF, SHORT))).json()
            tf, short = (q["id"] for q in made["questions"])
            await c.post(f"/quizzes/{made['id']}/submit", headers=hdr(),
                         json={"answers": [{"question_id": tf, "response": "true"}]})
            for q in (tf, short):
                await c.post(f"/quizzes/bookmarks/{q}", headers=hdr())
            r = (await c.put(f"/quizzes/custom/{made['id']}", headers=hdr(),
                             json=body({**SHORT, "correct_answer": "Lyon"}, {**TF, "topic": "Sky"}))).json()
            marks = (await c.get("/quizzes/bookmarks", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    new_short, same_tf = r["questions"]
    assert same_tf["id"] == tf and same_tf["topic"] == "Sky" and same_tf["ordinal"] == 1
    assert new_short["id"] != short and new_short["answer"] == "Lyon" and r["count"] == 2
    assert [m["question"]["id"] for m in marks] == [tf]
    async with pg_sessionmaker() as s:
        answered = (await s.execute(select(QuizAnswer.question_id))).scalars().all()
    assert answered == [tf]


async def test_short_grading_respects_own_key_and_burst_limit(pg_sessionmaker, tmp_path, monkeypatch):
    llm = ScriptedProvider(['{"grades": [{"id": 1, "correct": true}]}'])
    limiter = CountingLimiter()
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm], ai_requests_per_minute=1) as c:
            app.dependency_overrides[get_limiter] = lambda: limiter
            made = (await c.post("/quizzes/custom", headers=hdr(), json=body(SHORT))).json()
            answers = {"answers": [{"question_id": made["questions"][0]["id"], "response": "Paris"}]}
            url = f"/quizzes/{made['id']}/submit"
            async with pg_sessionmaker() as s:
                await s.execute(update(Plan).values(daily_request_cap=0))
                await s.commit()
            capped = await c.post(url, headers=hdr(), json=answers)
            limiter.counts.clear()

            async def own_key(*a):
                return True

            monkeypatch.setattr("app.entitlements.has_usable_key", own_key)
            ok = await c.post(url, headers=hdr(), json=answers)
            burst = await c.post(url, headers=hdr(), json=answers)
    finally:
        app.dependency_overrides.clear()
    assert capped.status_code == 429 and ok.status_code == 200 and ok.json()["score"] == 1
    assert burst.status_code == 429 and llm.calls == 1
