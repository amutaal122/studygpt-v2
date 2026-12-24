"""Share links: a student shares a summary, note or flashcard deck as a read-only page anyone with the link can
open. Signed-in visitors can save their own copy. The public view never shows who shared it, the owner's
document ids, or flashcard review state. Content is live: edits show up; deleting the item or the link ends it."""

import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.models import Card, Deck, Note, ShareLink, Summary, User
from app.routers.flashcards import _check_card_cap
from app.ratelimit import limit_ip
from app.routers.notes import MAX_CONTENT, MAX_NOTES

router = APIRouter(tags=["shares"])

Kind = Literal["summary", "note", "deck"]
MODELS = {"summary": Summary, "note": Note, "deck": Deck}
MAX_PUBLIC_CARDS = 1000


class ShareIn(BaseModel):
    kind: Kind
    item_id: str


async def _owned(session: AsyncSession, user: User, kind: str, item_id: str):
    item = await session.get(MODELS[kind], item_id)
    if item is None or item.user_id != user.id:  # same 404 for missing and foreign
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return item


async def _link(session: AsyncSession, user_id: str, kind: str, item_id: str) -> ShareLink | None:
    return (await session.execute(select(ShareLink).where(
        ShareLink.user_id == user_id, ShareLink.kind == kind, ShareLink.item_id == item_id))).scalar_one_or_none()


@router.post("/shares")
async def create_share(body: ShareIn, user: User = Depends(get_current_user),
                       session: AsyncSession = Depends(get_session)):
    """Create the item's share link, or return the existing one."""
    await _owned(session, user, body.kind, body.item_id)
    link = await _link(session, user.id, body.kind, body.item_id)
    if link is None:
        link = ShareLink(token=secrets.token_urlsafe(16), user_id=user.id, kind=body.kind, item_id=body.item_id)
        session.add(link)
        await session.commit()
    return {"token": link.token, "kind": link.kind, "item_id": link.item_id}


@router.get("/shares/{kind}/{item_id}")
async def get_share(kind: Kind, item_id: str, user: User = Depends(get_current_user),
                    session: AsyncSession = Depends(get_session)):
    await _owned(session, user, kind, item_id)
    link = await _link(session, user.id, kind, item_id)
    return {"token": link.token if link else None}


@router.delete("/shares/{kind}/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def stop_sharing(kind: Kind, item_id: str, user: User = Depends(get_current_user),
                       session: AsyncSession = Depends(get_session)):
    await session.execute(delete(ShareLink).where(
        ShareLink.user_id == user.id, ShareLink.kind == kind, ShareLink.item_id == item_id))
    await session.commit()


async def _shared_item(session: AsyncSession, token: str):
    link = (await session.execute(select(ShareLink).where(ShareLink.token == token))).scalar_one_or_none()
    item = await session.get(MODELS[link.kind], link.item_id) if link else None
    if link is None or item is None or item.user_id != link.user_id:
        if link is not None:  # the item was deleted: the link is dead, drop it
            await session.delete(link)
            await session.commit()
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link does not exist or is no longer shared.")
    return link, item


async def _cards(session: AsyncSession, deck_id: str) -> list[Card]:
    return list((await session.execute(select(Card).where(Card.deck_id == deck_id)
                                       .order_by(Card.ordinal).limit(MAX_PUBLIC_CARDS))).scalars().all())


@router.get("/public/{token}", dependencies=[Depends(limit_ip("public", "public_views_per_minute"))])
async def public_view(token: str, session: AsyncSession = Depends(get_session)):
    """No sign-in needed. Only what the page shows: no owner, no document ids, no review state."""
    link, item = await _shared_item(session, token)
    if link.kind == "summary":
        return {"kind": "summary", "title": item.title, "summary_kind": item.kind, "content": item.content,
                "sources": [{"n": s.get("n"), "filename": s.get("filename"), "page": s.get("page")}
                            for s in item.sources or []],
                "updated_at": item.created_at}
    if link.kind == "note":
        return {"kind": "note", "title": item.title, "content": item.content, "updated_at": item.updated_at}
    cards = await _cards(session, item.id)
    return {"kind": "deck", "title": item.title, "updated_at": item.created_at,
            "cards": [{"front": c.front, "back": c.back, "topic": c.topic} for c in cards]}


def _summary_as_note(s: Summary) -> str:
    refs = [f"[{x.get('n')}] {x.get('filename')}" + (f", p. {x['page']}" if x.get("page") else "")
            for x in s.sources or []]
    return s.content + ("\n\n---\n**Sources** (in the original owner's documents)\n\n" + "\n".join(f"- {r}" for r in refs)
                        if refs else "")


@router.post("/public/{token}/copy", status_code=status.HTTP_201_CREATED, dependencies=[Depends(limit_ip("copy", 20))])
async def save_copy(token: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """Save a copy into the visitor's own account: decks as decks, notes and summaries as notes."""
    link, item = await _shared_item(session, token)
    if link.kind == "deck":
        cards = await _cards(session, item.id)
        await _check_card_cap(session, user, len(cards))
        deck = Deck(user_id=user.id, title=item.title[:200], document_ids=[])
        session.add(deck)
        await session.flush()
        for i, c in enumerate(cards):
            session.add(Card(deck_id=deck.id, user_id=user.id, ordinal=i, front=c.front, back=c.back,
                             topic=c.topic, source={}))  # fresh review state; no link to the owner's documents
        await session.commit()
        return {"kind": "deck", "id": deck.id}
    if (await session.scalar(select(func.count(Note.id)).where(Note.user_id == user.id))) >= MAX_NOTES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"You can keep up to {MAX_NOTES} notes. Delete some to add more.")
    content = _summary_as_note(item) if link.kind == "summary" else item.content
    note = Note(user_id=user.id, title=item.title[:200], content=content[:MAX_CONTENT])
    session.add(note)
    await session.commit()
    return {"kind": "note", "id": note.id}
