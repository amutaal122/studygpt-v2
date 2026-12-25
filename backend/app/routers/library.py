"""Shared open-licensed reference library: browse the sources and search them. Signed-in students only."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.ingestion.embedder import Embedder
from app.library.search import library_search
from app.models import LibrarySource, User
from app.ratelimit import check_user, get_limiter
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


@router.get("/health")
async def health(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """How fresh the library is. Fetch errors stay in the server log; students see only which titles are affected."""
    rows = (await session.execute(select(LibrarySource).order_by(LibrarySource.title))).scalars().all()
    return {"ready": sum(s.status == "ready" for s in rows), "total": len(rows),
            "last_updated": max((s.fetched_at for s in rows if s.fetched_at), default=None),
            "problems": [{"title": s.title, "serving_older_copy": s.status == "ready"} for s in rows if s.error]}


@router.get("/search")
async def search_library(q: str = Query(min_length=2, max_length=200), subject: str | None = Query(None, max_length=40),
                         limit: int = Query(8, ge=1, le=20), user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session), embedder: Embedder = Depends(get_query_embedder),
                         limiter=Depends(get_limiter), settings: Settings = Depends(get_settings)):
    await check_user(limiter, "library", user.id, settings.library_searches_per_minute)
    result = await library_search(session, q, embedder, subject=subject, limit=limit)
    return [{"source_slug": h.source_slug, "title": h.title, "url": h.url, "license": h.license,
             "attribution": h.attribution, "heading": h.heading, "snippet": h.text[:300],
             "score": round(h.score, 4)} for h in result.hits]
