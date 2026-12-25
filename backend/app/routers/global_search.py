"""Search across documents, notes, summaries, flashcard decks, and conversations."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.models import Conversation, Deck, Document, Note, Quiz, Summary, User

router = APIRouter(prefix="/global-search", tags=["search"])

LIMIT = 20


def _snippet(text: str | None, q: str, ctx: int = 80) -> str:
    """Return a short snippet around the first match of `q` in `text`."""
    if not text:
        return ""
    low = text.lower()
    idx = low.find(q.lower())
    if idx < 0:
        return text[:ctx * 2].strip()
    start = max(0, idx - ctx)
    end = min(len(text), idx + len(q) + ctx)
    s = text[start:end].replace("\n", " ").strip()
    return ("…" if start > 0 else "") + s + ("…" if end < len(text) else "")


@router.get("")
async def search(q: str = Query(min_length=1, max_length=200),
                 user: User = Depends(get_current_user),
                 session: AsyncSession = Depends(get_session)):
    """Case-insensitive substring search across the user's content. Returns up to 20 results, grouped by type."""
    results: list[dict] = []

    # Documents
    docs = (await session.execute(
        select(Document.id, Document.filename, Document.status, Document.created_at)
        .where(Document.user_id == user.id, func.lower(Document.filename).contains(q.lower(), autoescape=True))
        .order_by(Document.created_at.desc()).limit(LIMIT)
    )).all()
    for d in docs:
        results.append({"type": "document", "id": d.id, "title": d.filename,
                        "snippet": "", "url": "/documents", "created_at": d.created_at})

    # Notes
    notes = (await session.execute(
        select(Note.id, Note.title, Note.content, Note.updated_at)
        .where(Note.user_id == user.id,
               or_(func.lower(Note.title).contains(q.lower(), autoescape=True),
                   func.lower(Note.content).contains(q.lower(), autoescape=True)))
        .order_by(Note.updated_at.desc()).limit(LIMIT)
    )).all()
    for n in notes:
        results.append({"type": "note", "id": n.id, "title": n.title,
                        "snippet": _snippet(n.content, q), "url": f"/notes/{n.id}", "created_at": n.updated_at})

    # Summaries
    sums = (await session.execute(
        select(Summary.id, Summary.title, Summary.kind, Summary.content, Summary.created_at)
        .where(Summary.user_id == user.id,
               or_(func.lower(Summary.title).contains(q.lower(), autoescape=True),
                   func.lower(Summary.content).contains(q.lower(), autoescape=True)))
        .order_by(Summary.created_at.desc()).limit(LIMIT)
    )).all()
    for s in sums:
        results.append({"type": "summary", "id": s.id, "title": s.title,
                        "snippet": _snippet(s.content, q), "url": f"/summaries/{s.id}", "created_at": s.created_at})

    # Flashcard decks (by title)
    decks = (await session.execute(
        select(Deck.id, Deck.title, Deck.created_at)
        .where(Deck.user_id == user.id, func.lower(Deck.title).contains(q.lower(), autoescape=True))
        .order_by(Deck.created_at.desc()).limit(LIMIT)
    )).all()
    for d in decks:
        results.append({"type": "deck", "id": d.id, "title": d.title,
                        "snippet": "", "url": f"/flashcards/{d.id}", "created_at": d.created_at})

    # Quizzes (by title)
    quizzes = (await session.execute(
        select(Quiz.id, Quiz.title, Quiz.created_at)
        .where(Quiz.user_id == user.id, func.lower(Quiz.title).contains(q.lower(), autoescape=True))
        .order_by(Quiz.created_at.desc()).limit(LIMIT)
    )).all()
    for qz in quizzes:
        results.append({"type": "quiz", "id": qz.id, "title": qz.title,
                        "snippet": "", "url": f"/quiz?id={qz.id}", "created_at": qz.created_at})

    # Conversations (by title)
    convs = (await session.execute(
        select(Conversation.id, Conversation.title, Conversation.created_at)
        .where(Conversation.user_id == user.id, func.lower(Conversation.title).contains(q.lower(), autoescape=True))
        .order_by(Conversation.created_at.desc()).limit(LIMIT)
    )).all()
    for c in convs:
        results.append({"type": "chat", "id": c.id, "title": c.title,
                        "snippet": "", "url": f"/c/{c.id}", "created_at": c.created_at})

    # Sort all by recency and cap
    results.sort(key=lambda r: r["created_at"], reverse=True)
    for r in results:
        r["created_at"] = r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"])
    return results[:LIMIT]
