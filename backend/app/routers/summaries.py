import logging
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.entitlements import require_feature
from app.levels import Level
from app.llm.base import AllProvidersUnavailable
from app.llm.router import LLMRouter
from app.models import Summary, User
from app.quiz.generate import NoContent
from app.routers.chat import get_llm_router
from app.summary.generate import SummaryFailed, generate_summary

log = logging.getLogger("studygpt.summary")
router = APIRouter(prefix="/summaries", tags=["summaries"])


class SummaryRequest(BaseModel):
    document_ids: list[str] | None = Field(default=None, max_length=20)
    kind: Literal["brief", "detailed", "study_guide", "past_paper", "mind_map", "audio", "predicted"] = "brief"
    level: Level | None = None
    refresh: bool = False  # regenerate instead of reusing the saved summary


def _out(s: Summary, cached: bool | None = None) -> dict:
    out = {"id": s.id, "title": s.title, "kind": s.kind, "content": s.content, "sources": s.sources,
           "coverage": {"sections_used": s.sections_used, "sections_total": s.sections_total},
           "document_ids": list(s.document_ids), "created_at": s.created_at}
    if cached is not None:
        out["cached"] = cached
    return out


@router.post("")
async def create_summary(req: SummaryRequest, user: User = Depends(require_feature("summary")),
                         session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_llm_router)):
    """Summarise the student's documents, with [n] citations that map to `sources`.
    An identical request (same documents, unchanged, same kind) returns the saved summary without spending tokens."""
    try:
        s, cached = await generate_summary(session, user.id, llm, document_ids=req.document_ids, kind=req.kind,
                                           level=req.level or user.level, refresh=req.refresh)
    except NoContent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "No processed document content to summarise. Upload a document and wait until it is ready.")
    except AllProvidersUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI service is busy. Please try again in a minute.")
    except SummaryFailed:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not produce a reliable summary. Please try again.")
    return _out(s, cached)


@router.get("")
async def list_summaries(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(Summary).where(Summary.user_id == user.id)
                                  .order_by(Summary.created_at.desc()).limit(200))).scalars().all()
    return [{"id": s.id, "title": s.title, "kind": s.kind, "created_at": s.created_at} for s in rows]


async def _own(session: AsyncSession, user: User, summary_id: str) -> Summary:
    s = await session.get(Summary, summary_id)
    if s is None or s.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Summary not found")
    return s


@router.get("/{summary_id}")
async def get_summary(summary_id: str, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    return _out(await _own(session, user, summary_id))


@router.delete("/{summary_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_summary(summary_id: str, user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session)):
    await session.delete(await _own(session, user, summary_id))
    await session.commit()
