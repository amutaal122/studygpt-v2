"""Shared open-licensed reference library: browse the sources and search them. Signed-in students only."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.ingestion.embedder import Embedder
from app.library.search import library_search
from app.models import LibrarySource, User
from app.routers.search import get_query_embedder

router = APIRouter(prefix="/library", tags=["library"])


@router.get("/sources")
async def list_sources(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(
        select(LibrarySource).where(LibrarySource.status == "ready")
        .order_by(LibrarySource.subject, LibrarySource.title)
    )).scalars().all()
    return [{"slug": s.slug, "title": s.title, "subject": s.subject, "url": s.url, "license": s.license,
             "license_url": s.license_url, "attribution": s.attribution, "fetched_at": s.fetched_at,
             "status": s.status} for s in rows]


@router.get("/search")
async def search_library(q: str = Query(min_length=2, max_length=200), subject: str | None = Query(None, max_length=40),
                         limit: int = Query(8, ge=1, le=20), user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session), embedder: Embedder = Depends(get_query_embedder)):
    result = await library_search(session, q, embedder, subject=subject, limit=limit)
    return [{"source_slug": h.source_slug, "title": h.title, "url": h.url, "license": h.license,
             "attribution": h.attribution, "heading": h.heading, "snippet": h.text[:300],
             "score": round(h.score, 4)} for h in result.hits]
