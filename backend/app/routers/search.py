from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import get_session
from app.entitlements import record_usage, require_feature
from app.ingestion.embedder import Embedder, get_embedder
from app.models import User
from app.retrieval import hybrid_search

router = APIRouter(prefix="/search", tags=["search"])


class SearchHitOut(BaseModel):
    chunk_id: str
    document_id: str
    filename: str
    page: int | None
    heading: str | None
    text: str
    score: float
    similarity: float | None
    matched_by: list[str]


class SearchOut(BaseModel):
    query: str
    top_similarity: float | None  # cosine of the best vector match; low = weak retrieval, prefer refusing
    hits: list[SearchHitOut]


def get_query_embedder(settings: Settings = Depends(get_settings)) -> Embedder:
    return get_embedder(settings.embedder_backend, settings.embedder_model, settings.embedding_dim,
                        settings.embedder_truncate_dim, settings.embedder_max_seq_length)


@router.get("", response_model=SearchOut)
async def search(
    q: Annotated[str, Query(min_length=1, max_length=500)],
    document_id: Annotated[list[str] | None, Query(max_length=20)] = None,
    k: Annotated[int, Query(ge=1, le=20)] = 8,
    user: User = Depends(require_feature("chat")),
    session: AsyncSession = Depends(get_session),
    embedder: Embedder = Depends(get_query_embedder),
):
    """Semantic + keyword search over the caller's ready documents, with page/slide citations."""
    result = await hybrid_search(session, user.id, q, embedder, document_ids=document_id, limit=k)
    await record_usage(session, user.id, "search", embedder.name, 0, 0)  # counts toward the daily request cap
    return SearchOut(query=q, top_similarity=result.top_similarity,
                     hits=[SearchHitOut(**h.__dict__) for h in result.hits])
