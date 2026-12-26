from datetime import date, datetime, timedelta

from app import studytime
from app.main import app
from app.models import Card, Conversation, Deck, Message, Quiz, QuizAnswer, QuizAttempt, QuizQuestion, Review, User
from app.routers.progress import streaks
from tests.integration.test_chat import hdr, make_client

D = date(2026, 12, 23)


def days(*offsets):
    return {D - timedelta(days=o) for o in offsets}


def test_streak_counts_consecutive_days_and_survives_until_a_day_is_missed():
    assert streaks(set(), D) == (0, 0)
    assert streaks(days(0, 1, 2), D) == (3, 3)
    assert streaks(days(1, 2), D) == (2, 2)  # nothing yet today: the streak is still alive
    assert streaks(days(2, 3), D) == (0, 2)  # yesterday missed: broken
    assert streaks(days(0, 1, 5, 6, 7, 8), D) == (2, 4)  # longest run is older than the current one
    assert streaks(days(0, 2), D) == (1, 1)


def at(day_offset, hour=12):
    d = datetime.now(studytime.study_tz()).replace(hour=hour, minute=0, second=0, microsecond=0)
    return d - timedelta(days=day_offset)


async def seed(maker, user_id="alice"):
    async with maker() as s:
        if await s.get(User, user_id) is None:
            s.add(User(id=user_id, plan_code="free"))
            await s.flush()
        deck = Deck(user_id=user_id, title="d")
        quiz = Quiz(user_id=user_id, title="q", difficulty="medium", requested=2)
        conv = Conversation(user_id=user_id, title="c")
        s.add_all([deck, quiz, conv])
        await s.flush()
        card = Card(deck_id=deck.id, user_id=user_id, ordinal=0, front="f", back="b")
        qs = [QuizQuestion(quiz_id=quiz.id, ordinal=i, type="tf", question="?", answer="true", explanation="e",
                           source={}, topic=t) for i, t in enumerate(["Ribosomes", "Ribosomes"])]
        s.add_all([card, *qs])
        await s.flush()
        for off, rating in [(0, "good"), (1, "again"), (2, "easy")]:
            s.add(Review(card_id=card.id, user_id=user_id, rating=rating, prev_interval_days=0, new_interval_days=1,
                         reviewed_at=at(off)))
        attempt = QuizAttempt(quiz_id=quiz.id, user_id=user_id, score=1, graded=2, total=2, created_at=at(1))
        s.add(attempt)
        await s.flush()
        s.add_all([QuizAnswer(attempt_id=attempt.id, question_id=qs[0].id, response="true", correct=True),
                   QuizAnswer(attempt_id=attempt.id, question_id=qs[1].id, response="false", correct=False)])
        s.add(Message(conversation_id=conv.id, role="user", content="q", created_at=at(2)))
        s.add(Message(conversation_id=conv.id, role="assistant", content="a", created_at=at(5)))  # not the student's activity
        await s.commit()


async def test_progress_summarises_streak_activity_flashcards_and_quizzes(pg_sessionmaker, tmp_path):
    await seed(pg_sessionmaker)
    await seed(pg_sessionmaker, "bob")  # someone else's activity must not leak in
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.get("/progress", headers=hdr())
            anon = await c.get("/progress")
    finally:
        app.dependency_overrides.clear()
    assert anon.status_code == 401 and r.status_code == 200
    b = r.json()
    assert b["streak"] == {"current_days": 3, "longest_days": 3, "studied_today": True}
    assert len(b["activity"]) == 28 and b["activity"][-1]["reviews"] == 1
    by_age = {i: b["activity"][27 - i] for i in range(4)}
    assert (by_age[1]["reviews"], by_age[1]["quizzes"]) == (1, 1) and by_age[2]["questions"] == 1
    assert b["activity"][27 - 5]["questions"] == 0  # assistant messages do not count
    assert b["flashcards"]["cards"] == 1 and b["flashcards"]["reviews_30d"] == 3
    assert b["quizzes"]["attempts_30d"] == 1 and b["quizzes"]["average_percent_30d"] == 50.0
    assert [t["topic"] for t in b["quizzes"]["weak_topics"]] == ["Ribosomes"]
    assert b["documents_ready"] == 0


async def test_new_student_gets_an_empty_but_valid_report(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:
            r = await c.get("/progress", headers=hdr("newbie"))
    finally:
        app.dependency_overrides.clear()
    b = r.json()
    assert r.status_code == 200 and b["streak"] == {"current_days": 0, "longest_days": 0, "studied_today": False}
    assert all(a["reviews"] == a["quizzes"] == a["questions"] == 0 for a in b["activity"])
    assert b["quizzes"] == {"attempts_30d": 0, "average_percent_30d": None, "weak_topics": []}
    assert b["flashcards"]["cards"] == 0
