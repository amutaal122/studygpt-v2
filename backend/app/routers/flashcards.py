import csv
import io
import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import PurePosixPath

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Annotated, Literal

from app import studytime
from app.auth import get_current_user
from app.db import get_session
from app.entitlements import ensure_feature, require_feature
from app.flashcards.generate import CardGenerationFailed, NoContent, generate_deck
from app.flashcards.scheduler import CardState, preview, schedule
from app.levels import Level
from app.llm.base import AllProvidersUnavailable
from app.llm.router import LLMRouter
from app.models import Card, Deck, Review, User
from app.ratelimit import limit_ip
from app.routers.chat import get_llm_router

log = logging.getLogger("studygpt.flashcards")
router = APIRouter(prefix="/flashcards", tags=["flashcards"])
public_router = APIRouter(prefix="/flashcards", tags=["flashcards"])  # viewing a shared deck needs no sign-in

MAX_CARDS_PER_USER = 5000  # storage guard


class DeckRequest(BaseModel):
    document_ids: list[str] | None = Field(default=None, max_length=20)
    n_cards: int = Field(default=10, ge=1, le=40)
    level: Level | None = None


class CardIn(BaseModel):
    front: str = Field(min_length=1, max_length=600)
    back: str = Field(min_length=1, max_length=1200)
    topic: str = Field(default="", max_length=120)


class CardPatch(BaseModel):
    front: str | None = Field(default=None, min_length=1, max_length=600)
    back: str | None = Field(default=None, min_length=1, max_length=1200)
    topic: str | None = Field(default=None, max_length=120)


class ReviewIn(BaseModel):
    rating: Literal["again", "hard", "good", "easy"]


def _state(c: Card) -> CardState:
    return CardState(ease=float(c.ease), interval_days=c.interval_days, repetitions=c.repetitions, lapses=c.lapses)


def _card_out(c: Card, now: datetime | None = None) -> dict:
    out = {"id": c.id, "deck_id": c.deck_id, "front": c.front, "back": c.back, "topic": c.topic, "source": c.source,
           "due_at": c.due_at, "interval_days": c.interval_days, "repetitions": c.repetitions, "lapses": c.lapses,
           "ease": float(c.ease), "new": c.last_reviewed_at is None}
    if now is not None:
        out["next_intervals"] = preview(_state(c), now)
    return out


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _deck(session: AsyncSession, user: User, deck_id: str) -> Deck:
    d = await session.get(Deck, deck_id)
    if d is None or d.user_id != user.id:  # same 404 for missing and foreign
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Deck not found")
    return d


async def _card(session: AsyncSession, user: User, card_id: str) -> Card:
    c = await session.get(Card, card_id)
    if c is None or c.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Card not found")
    return c


async def _check_card_cap(session: AsyncSession, user: User, adding: int) -> None:
    n = (await session.execute(select(func.count(Card.id)).where(Card.user_id == user.id))).scalar_one()
    if n + adding > MAX_CARDS_PER_USER:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            {"message": f"Card limit ({MAX_CARDS_PER_USER}) reached", "upgrade": True})


@router.post("/decks", status_code=status.HTTP_201_CREATED)
async def create_deck(req: DeckRequest, user: User = Depends(require_feature("flashcards")),
                      session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_llm_router)):
    """Generate a deck from the student's processed documents. Each card keeps its source quote."""
    await _check_card_cap(session, user, req.n_cards)
    try:
        deck, cards = await generate_deck(session, user.id, llm, document_ids=req.document_ids, n_cards=req.n_cards,
                                       level=req.level or user.level)
    except NoContent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "No processed document content to build flashcards from. Upload a document and wait "
                            "until it is ready.")
    except AllProvidersUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI service is busy. Please try again in a minute.")
    except CardGenerationFailed as e:
        log.warning("flashcard generation failed: %s", e)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not generate reliable flashcards from this content. "
                                                         "Try again or choose a different document.")
    return {"id": deck.id, "title": deck.title, "count": len(cards), "requested": req.n_cards,
            "cards": [_card_out(c) for c in cards]}


MAX_IMPORT_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_IMPORT_CARDS = 500
_HEADER_NAMES = {"front", "back", "topic"}


@router.post("/decks/import", status_code=status.HTTP_201_CREATED)
async def import_deck(file: UploadFile, user: User = Depends(require_feature("flashcards")),
                      session: AsyncSession = Depends(get_session)):
    raw = await file.read()
    if len(raw) > MAX_IMPORT_BYTES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "File too large (max 2 MB)")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "File must be UTF-8 encoded")

    if not text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Empty or unreadable file")
    try:
        dialect = csv.Sniffer().sniff(text[:2048], delimiters="\t,")
        rows = list(csv.reader(io.StringIO(text), dialect))
    except csv.Error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Could not read the file. Put front and back on each line, separated by a comma or a tab.")
    if not rows:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Empty file")

    start = 0
    if len(rows[0]) >= 2 and {c.strip().lower() for c in rows[0][:3] if c.strip()} <= _HEADER_NAMES:
        start = 1

    data_rows = [r for r in rows[start:] if any(c.strip() for c in r)]
    if not data_rows:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "No cards found in file")
    if len(data_rows) > MAX_IMPORT_CARDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"Too many cards ({len(data_rows)}). Maximum is {MAX_IMPORT_CARDS}")

    for i, r in enumerate(data_rows):
        if len(r) < 2 or not r[0].strip() or not r[1].strip():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                f"Row {start + i + 1}: front and back are required")

    await _check_card_cap(session, user, len(data_rows))

    title = PurePosixPath(file.filename or "Import").stem or "Import"
    deck = Deck(user_id=user.id, title=title)
    session.add(deck)
    await session.flush()

    cards = []
    for idx, r in enumerate(data_rows):
        card = Card(deck_id=deck.id, user_id=user.id, ordinal=idx + 1,
                    front=r[0].strip()[:600], back=r[1].strip()[:1200],
                    topic=(r[2].strip()[:120] if len(r) > 2 else ""), source={})
        session.add(card)
        cards.append(card)
    await session.commit()
    return {"id": deck.id, "title": deck.title, "count": len(cards)}


@router.get("/decks")
async def list_decks(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    now = _now()
    decks = (await session.execute(select(Deck).where(Deck.user_id == user.id).order_by(Deck.created_at.desc())
                                   .limit(200))).scalars().all()
    counts = {d_id: (total, due) for d_id, total, due in (await session.execute(
        select(Card.deck_id, func.count(Card.id), func.count(Card.id).filter(Card.due_at <= now))
        .where(Card.user_id == user.id).group_by(Card.deck_id))).all()}
    return [{"id": d.id, "title": d.title, "created_at": d.created_at,
             "cards": counts.get(d.id, (0, 0))[0], "due": counts.get(d.id, (0, 0))[1],
             "share_token": d.share_token} for d in decks]


@router.get("/decks/{deck_id}")
async def get_deck(deck_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    deck = await _deck(session, user, deck_id)
    cards = (await session.execute(select(Card).where(Card.deck_id == deck.id).order_by(Card.ordinal))).scalars().all()
    return {"id": deck.id, "title": deck.title, "created_at": deck.created_at, "cards": [_card_out(c) for c in cards]}


@router.delete("/decks/{deck_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_deck(deck_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    await session.delete(await _deck(session, user, deck_id))
    await session.commit()


@router.post("/decks/{deck_id}/cards", status_code=status.HTTP_201_CREATED)
async def add_card(deck_id: str, body: CardIn, user: User = Depends(get_current_user),
                   session: AsyncSession = Depends(get_session)):
    """Add your own card to a deck (no LLM, no quota). It is due immediately."""
    ensure_feature(user, "flashcards")
    deck = await _deck(session, user, deck_id)
    await _check_card_cap(session, user, 1)
    last = (await session.execute(select(func.coalesce(func.max(Card.ordinal), 0)).where(Card.deck_id == deck.id))).scalar_one()
    card = Card(deck_id=deck.id, user_id=user.id, ordinal=last + 1, front=body.front.strip(), back=body.back.strip(),
                topic=body.topic.strip(), source={})
    session.add(card)
    await session.commit()
    return _card_out(card)


@router.patch("/cards/{card_id}")
async def edit_card(card_id: str, body: CardPatch, user: User = Depends(get_current_user),
                    session: AsyncSession = Depends(get_session)):
    card = await _card(session, user, card_id)
    for field in ("front", "back", "topic"):
        v = getattr(body, field)
        if v is not None:
            if field != "topic" and not v.strip():
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field} cannot be blank")
            setattr(card, field, v.strip())
    await session.commit()
    return _card_out(card)


@router.delete("/cards/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_card(card_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    await session.delete(await _card(session, user, card_id))
    await session.commit()


@router.get("/due")
async def due_cards(deck_id: str | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 20,
                    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """Cards due now (oldest first), each with what every rating button would schedule."""
    now = _now()
    stmt = select(Card).where(Card.user_id == user.id, Card.due_at <= now)
    if deck_id:
        await _deck(session, user, deck_id)
        stmt = stmt.where(Card.deck_id == deck_id)
    cards = (await session.execute(stmt.order_by(Card.due_at, Card.ordinal).limit(limit))).scalars().all()
    return {"count": len(cards), "cards": [_card_out(c, now) for c in cards]}


@router.post("/cards/{card_id}/review")
async def review_card(card_id: str, body: ReviewIn, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    """Record how well the student remembered the card and schedule its next review (SM-2)."""
    ensure_feature(user, "flashcards")
    card = await _card(session, user, card_id)
    now = _now()
    prev = _state(card)
    new, due = schedule(prev, body.rating, now)
    card.ease, card.interval_days = Decimal(str(round(new.ease, 2))), new.interval_days
    card.repetitions, card.lapses = new.repetitions, new.lapses
    card.due_at, card.last_reviewed_at = due, now
    session.add(Review(card_id=card.id, user_id=user.id, rating=body.rating, prev_interval_days=prev.interval_days,
                       new_interval_days=new.interval_days, reviewed_at=now))
    await session.commit()
    return _card_out(card, now)


@router.get("/stats")
async def stats(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    now = _now()
    today_start = studytime.day_start(studytime.today())
    total, due, new = (await session.execute(select(
        func.count(Card.id), func.count(Card.id).filter(Card.due_at <= now),
        func.count(Card.id).filter(Card.last_reviewed_at.is_(None))).where(Card.user_id == user.id))).one()
    today = (await session.execute(select(func.count(Review.id)).where(
        Review.user_id == user.id, Review.reviewed_at >= today_start))).scalar_one()
    month = (await session.execute(select(Review.rating, func.count(Review.id)).where(
        Review.user_id == user.id, Review.reviewed_at >= now - timedelta(days=30)).group_by(Review.rating))).all()
    by = dict(month)
    n30 = sum(by.values())
    return {"cards": total, "due": due, "new": new, "reviewed_today": today, "reviews_30d": n30,
            "retention_30d": round((by.get("good", 0) + by.get("easy", 0) + by.get("hard", 0)) / n30, 3) if n30 else None}


def _tsv(s: str) -> str:
    s = " ".join((s or "").split())  # no tabs/newlines inside a field
    return " " + s if s[:1] in ("=", "+", "-", "@") else s  # neutralise spreadsheet formula injection


@router.get("/decks/{deck_id}/export", response_class=PlainTextResponse)
async def export_deck(deck_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """Tab-separated front, back, tags: import into Anki via File > Import."""
    deck = await _deck(session, user, deck_id)
    cards = (await session.execute(select(Card).where(Card.deck_id == deck.id).order_by(Card.ordinal))).scalars().all()
    lines = [f"{_tsv(c.front)}\t{_tsv(c.back)}\t{_tsv(c.topic).replace(' ', '_')}" for c in cards]
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/tab-separated-values; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="deck.tsv"'})


# ── Deck sharing ────────────────────────────────────────────────────


@router.post("/decks/{deck_id}/share")
async def share_deck(deck_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    deck = await _deck(session, user, deck_id)
    if not deck.share_token:
        deck.share_token = str(uuid.uuid4())
        await session.commit()
    return {"share_url": f"/shared/deck/{deck.share_token}"}


@router.delete("/decks/{deck_id}/share", status_code=status.HTTP_204_NO_CONTENT)
async def unshare_deck(deck_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    deck = await _deck(session, user, deck_id)
    deck.share_token = None
    await session.commit()


@public_router.get("/shared/{token}", dependencies=[Depends(limit_ip("public", "public_views_per_minute"))])
async def get_shared_deck(token: str, session: AsyncSession = Depends(get_session)):
    deck = (await session.execute(select(Deck).where(Deck.share_token == token))).scalar_one_or_none()
    if deck is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Shared deck not found")
    cards = (await session.execute(select(Card).where(Card.deck_id == deck.id).order_by(Card.ordinal))).scalars().all()
    return {"title": deck.title, "card_count": len(cards), "cards": [{"front": c.front, "back": c.back} for c in cards]}


@router.post("/shared/{token}/clone", status_code=status.HTTP_201_CREATED)
async def clone_shared_deck(token: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    deck = (await session.execute(select(Deck).where(Deck.share_token == token))).scalar_one_or_none()
    if deck is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Shared deck not found")
    if deck.user_id == user.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cannot clone your own deck")
    cards = (await session.execute(select(Card).where(Card.deck_id == deck.id).order_by(Card.ordinal))).scalars().all()
    await _check_card_cap(session, user, len(cards))
    new_deck = Deck(user_id=user.id, title=deck.title)
    session.add(new_deck)
    await session.flush()
    for i, c in enumerate(cards):
        session.add(Card(deck_id=new_deck.id, user_id=user.id, ordinal=i + 1,
                         front=c.front, back=c.back, topic=c.topic, source={}))
    await session.commit()
    return {"id": new_deck.id, "title": new_deck.title, "cards": len(cards)}
