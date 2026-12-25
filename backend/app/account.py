"""A student's own data: download everything, or delete everything they made.

Deleting keeps the account row, the plan and the usage ledger: the student stays signed in on the same plan,
and "delete my data, start over" cannot be used to reset a monthly quota.
"""
import datetime as dt
import decimal
import logging
from pathlib import Path

import anyio
from sqlalchemy import delete, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Card, Conversation, Deck, Document, FocusSession, Highlight, Message, Note, Quiz, QuizAnswer, QuizAttempt, QuizBookmark,
    QuizQuestion, Review, ShareLink, StudyPlan, StudySession, Summary, User, UserApiKey,
)

log = logging.getLogger("studygpt.account")

# Columns never exported: file locations on the server and the search vectors.
_SKIP = {"storage_path", "embedding", "key_encrypted", "user_id"}


def _value(v):
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


def row(obj) -> dict:
    # Column name in the file, attribute name on the object: they differ for study_sessions.metadata.
    out = {a.columns[0].name: _value(getattr(obj, a.key)) for a in inspect(type(obj)).column_attrs
           if a.columns[0].name not in _SKIP}
    if hasattr(obj, "document_ids"):  # summaries, quizzes, decks and plans list the documents they came from
        out["document_ids"] = list(obj.document_ids)
    return out


async def _all(session: AsyncSession, model, *where, order=None) -> list[dict]:
    stmt = select(model).where(*where)
    if order is not None:
        stmt = stmt.order_by(order)
    return [row(o) for o in (await session.execute(stmt)).scalars().all()]


async def export_data(session: AsyncSession, user: User) -> dict:
    uid = user.id
    convs = await _all(session, Conversation, Conversation.user_id == uid, order=Conversation.created_at)
    for c in convs:
        c["messages"] = await _all(session, Message, Message.conversation_id == c["id"], order=Message.created_at)
    quizzes = await _all(session, Quiz, Quiz.user_id == uid, order=Quiz.created_at)
    for q in quizzes:
        q["questions"] = await _all(session, QuizQuestion, QuizQuestion.quiz_id == q["id"], order=QuizQuestion.ordinal)
    attempts = await _all(session, QuizAttempt, QuizAttempt.user_id == uid, order=QuizAttempt.created_at)
    for a in attempts:
        a["answers"] = await _all(session, QuizAnswer, QuizAnswer.attempt_id == a["id"])
    decks = await _all(session, Deck, Deck.user_id == uid, order=Deck.created_at)
    for d in decks:
        d["cards"] = await _all(session, Card, Card.deck_id == d["id"], order=Card.ordinal)
    keys = (await session.execute(select(UserApiKey).where(UserApiKey.user_id == uid))).scalars().all()
    return {
        "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "account": {"id": uid, "email": user.email, "plan": user.plan_code, "level": user.level,
                    "daily_goal_minutes": user.daily_goal_minutes, "student_email": user.student_email,
                    "student_verified_at": _value(user.student_verified_at),
                    "created_at": _value(user.created_at)},
        "documents": await _all(session, Document, Document.user_id == uid, order=Document.created_at),
        "conversations": convs,
        "notes": await _all(session, Note, Note.user_id == uid, order=Note.created_at),
        "summaries": await _all(session, Summary, Summary.user_id == uid, order=Summary.created_at),
        "study_plans": await _all(session, StudyPlan, StudyPlan.user_id == uid, order=StudyPlan.created_at),
        "focus_sessions": await _all(session, FocusSession, FocusSession.user_id == uid, order=FocusSession.started_at),
        "study_sessions": await _all(session, StudySession, StudySession.user_id == uid, order=StudySession.started_at),
        "highlights": await _all(session, Highlight, Highlight.user_id == uid, order=Highlight.created_at),
        "quiz_bookmarks": await _all(session, QuizBookmark, QuizBookmark.user_id == uid, order=QuizBookmark.created_at),
        "quizzes": quizzes,
        "quiz_attempts": attempts,
        "flashcard_decks": decks,
        "flashcard_reviews": await _all(session, Review, Review.user_id == uid),
        "share_links": await _all(session, ShareLink, ShareLink.user_id == uid),
        "own_api_keys": [{"provider": k.provider, "hint": k.hint} for k in keys],  # the keys themselves are never exported
        "notes_on_export": "Uploaded files are not included; use \"Download my files\" before deleting.",
    }


async def delete_data(session: AsyncSession, user: User) -> dict:
    """Delete everything the student created. Returns counts. Stored files are removed after the commit."""
    uid = user.id
    paths = [Path(p) for p in (await session.execute(
        select(Document.storage_path).where(Document.user_id == uid, Document.storage_path != ""))).scalars().all()]
    counts: dict[str, int] = {}

    async def wipe(name: str, model, *where):
        counts[name] = (await session.execute(delete(model).where(*where))).rowcount or 0

    # Children first (most also cascade in the database; being explicit keeps this correct if that changes).
    await wipe("study_sessions", StudySession, StudySession.user_id == uid)
    await wipe("highlights", Highlight, Highlight.user_id == uid)
    await wipe("quiz_bookmarks", QuizBookmark, QuizBookmark.user_id == uid)
    await wipe("reviews", Review, Review.user_id == uid)
    await wipe("cards", Card, Card.user_id == uid)
    await wipe("decks", Deck, Deck.user_id == uid)
    conv_ids = select(Conversation.id).where(Conversation.user_id == uid)
    await session.execute(delete(Message).where(Message.conversation_id.in_(conv_ids)))
    await wipe("conversations", Conversation, Conversation.user_id == uid)
    attempt_ids = select(QuizAttempt.id).where(QuizAttempt.user_id == uid)
    await session.execute(delete(QuizAnswer).where(QuizAnswer.attempt_id.in_(attempt_ids)))
    await wipe("quiz_attempts", QuizAttempt, QuizAttempt.user_id == uid)
    quiz_ids = select(Quiz.id).where(Quiz.user_id == uid)
    await session.execute(delete(QuizQuestion).where(QuizQuestion.quiz_id.in_(quiz_ids)))
    await wipe("quizzes", Quiz, Quiz.user_id == uid)
    await wipe("focus_sessions", FocusSession, FocusSession.user_id == uid)
    await wipe("study_plans", StudyPlan, StudyPlan.user_id == uid)
    await wipe("notes", Note, Note.user_id == uid)
    await wipe("summaries", Summary, Summary.user_id == uid)
    await wipe("share_links", ShareLink, ShareLink.user_id == uid)
    await wipe("own_api_keys", UserApiKey, UserApiKey.user_id == uid)
    await wipe("documents", Document, Document.user_id == uid)  # their chunks go with them (FK cascade)
    user.level = None
    await session.commit()
    for p in paths:  # after the commit: a failed file removal must not bring rows back
        try:
            await anyio.to_thread.run_sync(lambda p=p: p.unlink(missing_ok=True))
        except OSError as e:  # one locked file must not leave the others behind
            log.error("delete-data: could not remove %s: %s", p.name, type(e).__name__)
    return counts
