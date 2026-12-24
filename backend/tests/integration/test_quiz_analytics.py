import uuid

import pytest

from app.models import Quiz, QuizAttempt, QuizAnswer, QuizQuestion, User
from tests.integration.test_chat import hdr, make_client
from tests.fakes import FakeProvider


def _id():
    return str(uuid.uuid4())


async def _seed(pg_sessionmaker):
    """Seed a user with two quizzes and several attempts."""
    uid = "analytics-user"
    async with pg_sessionmaker() as s:
        s.add(User(id=uid, email="a@test.com"))
        await s.flush()

        quiz1_id = _id()
        quiz2_id = _id()
        s.add(Quiz(id=quiz1_id, user_id=uid, title="Biology Ch1", difficulty="easy", requested=3))
        s.add(Quiz(id=quiz2_id, user_id=uid, title="Chemistry Ch2", difficulty="hard", requested=2))
        await s.flush()

        q1 = _id()
        q2 = _id()
        q3 = _id()
        s.add(QuizQuestion(id=q1, quiz_id=quiz1_id, ordinal=1, type="mcq", question="Q1", answer="0", topic="mitochondria"))
        s.add(QuizQuestion(id=q2, quiz_id=quiz1_id, ordinal=2, type="tf", question="Q2", answer="true", topic="mitochondria"))
        s.add(QuizQuestion(id=q3, quiz_id=quiz2_id, ordinal=1, type="mcq", question="Q3", answer="1", topic="bonding"))
        await s.flush()

        # Attempt 1 on quiz1: 2/2
        a1 = _id()
        s.add(QuizAttempt(id=a1, quiz_id=quiz1_id, user_id=uid, score=2, graded=2, total=2))
        await s.flush()
        s.add(QuizAnswer(attempt_id=a1, question_id=q1, response="0", correct=True, graded_by="auto"))
        s.add(QuizAnswer(attempt_id=a1, question_id=q2, response="true", correct=True, graded_by="auto"))

        # Attempt 2 on quiz2: 0/1
        a2 = _id()
        s.add(QuizAttempt(id=a2, quiz_id=quiz2_id, user_id=uid, score=0, graded=1, total=1))
        await s.flush()
        s.add(QuizAnswer(attempt_id=a2, question_id=q3, response="0", correct=False, graded_by="auto"))

        await s.commit()
    return uid


@pytest.mark.asyncio
async def test_quiz_analytics_shape(pg_sessionmaker, tmp_path):
    uid = await _seed(pg_sessionmaker)
    async with await make_client(pg_sessionmaker, tmp_path, [FakeProvider("ok")]) as c:
        r = await c.get("/quizzes/analytics", headers=hdr(uid))
    assert r.status_code == 200
    body = r.json()
    assert body["attempts_total"] == 2
    assert body["average_score"] == pytest.approx(50.0, abs=0.2)  # (100 + 0) / 2
    assert body["best_score"] == 100.0
    assert isinstance(body["scores_over_time"], list)
    assert len(body["scores_over_time"]) == 2
    assert "by_difficulty" in body
    assert "easy" in body["by_difficulty"]
    assert body["by_difficulty"]["easy"]["attempts"] == 1
    assert isinstance(body["by_topic"], list)
    assert body["recent_streaks"]["best_correct"] >= 0
    # topic check
    topics = {t["topic"] for t in body["by_topic"]}
    assert "mitochondria" in topics


@pytest.mark.asyncio
async def test_quiz_analytics_empty(pg_sessionmaker, tmp_path):
    uid = "empty-user"
    async with pg_sessionmaker() as s:
        s.add(User(id=uid, email="e@test.com"))
        await s.commit()
    async with await make_client(pg_sessionmaker, tmp_path, [FakeProvider("ok")]) as c:
        r = await c.get("/quizzes/analytics", headers=hdr(uid))
    assert r.status_code == 200
    body = r.json()
    assert body["attempts_total"] == 0
    assert body["scores_over_time"] == []
