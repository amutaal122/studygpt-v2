from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.models import Document, Highlight, User

router = APIRouter(prefix="/highlights", tags=["highlights"])

VALID_COLORS = {"yellow", "green", "blue", "pink"}


class HighlightCreate(BaseModel):
    document_id: str
    text: str = Field(min_length=1, max_length=10_000)
    color: str = Field(default="yellow", max_length=20)
    note: str | None = Field(default=None, max_length=2000)
    page_or_chunk: int | None = None


class HighlightPatch(BaseModel):
    note: str | None = Field(default=None, max_length=2000)
    color: str | None = Field(default=None, max_length=20)


def _out(h: Highlight) -> dict:
    return {
        "id": h.id,
        "document_id": h.document_id,
        "text": h.text,
        "color": h.color,
        "note": h.note,
        "page_or_chunk": h.page_or_chunk,
        "created_at": h.created_at,
    }


async def _own(session: AsyncSession, user: User, highlight_id: str) -> Highlight:
    h = await session.get(Highlight, highlight_id)
    if h is None or h.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Highlight not found")
    return h


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_highlight(
    req: HighlightCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    doc = await session.get(Document, req.document_id)
    if doc is None or doc.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    if req.color not in VALID_COLORS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Color must be one of {sorted(VALID_COLORS)}")
    h = Highlight(
        user_id=user.id,
        document_id=req.document_id,
        text=req.text,
        color=req.color,
        note=req.note,
        page_or_chunk=req.page_or_chunk,
    )
    session.add(h)
    await session.commit()
    await session.refresh(h)
    return _out(h)


@router.get("")
async def list_highlights(
    document_id: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    q = select(Highlight).where(Highlight.user_id == user.id)
    if document_id:
        q = q.where(Highlight.document_id == document_id)
    q = q.order_by(Highlight.page_or_chunk.asc().nulls_last(), Highlight.created_at.asc())
    rows = await session.execute(q)
    return [_out(h) for h in rows.scalars().all()]


@router.patch("/{highlight_id}")
async def update_highlight(
    highlight_id: str,
    req: HighlightPatch,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    h = await _own(session, user, highlight_id)
    if req.note is not None:
        h.note = req.note
    if req.color is not None:
        if req.color not in VALID_COLORS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Color must be one of {sorted(VALID_COLORS)}")
        h.color = req.color
    await session.commit()
    await session.refresh(h)
    return _out(h)


@router.delete("/{highlight_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_highlight(
    highlight_id: str,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await session.delete(await _own(session, user, highlight_id))
    await session.commit()


@router.get("/export")
async def export_highlights(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    q = (
        select(Highlight, Document.filename)
        .join(Document, Highlight.document_id == Document.id)
        .where(Highlight.user_id == user.id)
        .order_by(Document.filename, Highlight.page_or_chunk.asc().nulls_last(), Highlight.created_at.asc())
    )
    rows = (await session.execute(q)).all()
    if not rows:
        return {"markdown": "# Highlights\n\nNo highlights yet."}

    lines: list[str] = ["# Highlights\n"]
    current_doc = ""
    for h, filename in rows:
        if filename != current_doc:
            current_doc = filename
            lines.append(f"\n## {filename}\n")
        prefix = f"(p.{h.page_or_chunk}) " if h.page_or_chunk is not None else ""
        lines.append(f"- {prefix}> {h.text}")
        if h.note:
            lines.append(f"  - {h.note}")
    return {"markdown": "\n".join(lines)}
