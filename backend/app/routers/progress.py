"""One screen of progress: study streak, daily activity, flashcards due, quiz results and weak topics.
Days are UTC (the student's time zone is not stored)."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.models import Conversation, Document, FocusSession, Message, QuizAttempt, Review, User
from app.routers.flashcards import stats as flashcard_stats
from app.routers.quizzes import weak_topics

router = APIRouter(prefix="/progress", tags=["progress"])

WINDOW_DAYS = 365  # streaks are counted over the last year
ACTIVITY_DAYS = 28


def streaks(days: set[date], today: date) -> tuple[int, int]:
    """(current, longest) runs of consecutive active days. The current streak is still alive when the
    student has not studied yet today but did yesterday: it only breaks once a whole day is missed."""
    if not days:
        return 0, 0
    longest = run = 0
    prev: date | None = None
    for d in sorted(days):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        longest = max(longest, run)
        prev = d
    d = today if today in days else today - timedelta(days=1)
    current = 0
    while d in days:
        current += 1
        d -= timedelta(days=1)
    return current, longest


async def _per_day(session: AsyncSession, day_col, user_filter, since: datetime, joins=()) -> dict[date, int]:
    day = cast(func.timezone("UTC", day_col), Date)
    stmt = select(day, func.count()).where(user_filter, day_col >= since).group_by(day)
    for j in joins:
        stmt = stmt.join(*j)
    return {d: n for d, n in (await session.execute(stmt)).all()}


@router.get("")
async def progress(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    now = datetime.now(timezone.utc)
    today = now.date()
    since = (now - timedelta(days=WINDOW_DAYS)).replace(hour=0, minute=0, second=0, microsecond=0)

    reviews = await _per_day(session, Review.reviewed_at, Review.user_id == user.id, since)
    quizzes = await _per_day(session, QuizAttempt.created_at, QuizAttempt.user_id == user.id, since)
    chats = await _per_day(session, Message.created_at, (Conversation.user_id == user.id) & (Message.role == "user"),
                           since, joins=[(Conversation, Conversation.id == Message.conversation_id)])
    focus = await _per_day(session, FocusSession.started_at, FocusSession.user_id == user.id, since)
    active = {d for src in (reviews, quizzes, chats, focus) for d, n in src.items() if n > 0}
    current, longest = streaks(active, today)

    activity = [{"date": (d := today - timedelta(days=i)).isoformat(), "reviews": reviews.get(d, 0),
                 "quizzes": quizzes.get(d, 0), "questions": chats.get(d, 0)}
                for i in range(ACTIVITY_DAYS - 1, -1, -1)]

    month_ago = now - timedelta(days=30)
    q = (await session.execute(select(func.count(QuizAttempt.id), func.sum(QuizAttempt.score), func.sum(QuizAttempt.graded))
                               .where(QuizAttempt.user_id == user.id, QuizAttempt.created_at >= month_ago))).one()
    attempts, score, graded = q[0], int(q[1] or 0), int(q[2] or 0)
    docs = (await session.execute(select(func.count(Document.id)).where(
        Document.user_id == user.id, Document.status == "ready"))).scalar_one()

    return {
        "streak": {"current_days": current, "longest_days": longest, "studied_today": today in active},
        "activity": activity,
        "flashcards": await flashcard_stats(user, session),
        "quizzes": {"attempts_30d": attempts,
                    "average_percent_30d": round(100 * score / graded, 1) if graded else None,
                    "weak_topics": [t for t in await weak_topics(user, session) if t["weak"]][:5]},
        "documents_ready": docs,
    }
