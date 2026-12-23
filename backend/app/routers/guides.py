import json
import logging
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.entitlements import require_feature
from app.guide.generate import run_guide
from app.ingestion.embedder import Embedder
from app.levels import Level
from app.llm.router import LLMRouter
from app.models import User
from app.config import Settings, get_settings
from app.routers.chat import get_llm_router, get_stream_sessionmaker
from app.routers.search import get_query_embedder

log = logging.getLogger("studygpt.guide")
router = APIRouter(prefix="/guides", tags=["guides"])


class GuideRequest(BaseModel):
    document_ids: list[str] | None = Field(default=None, max_length=20)
    level: Level | None = None
    refresh: bool = False


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/stream")
async def stream_guide(
    req: GuideRequest,
    user: User = Depends(require_feature("summary")),
    maker: async_sessionmaker[AsyncSession] = Depends(get_stream_sessionmaker),
    embedder: Embedder = Depends(get_query_embedder),
    llm: LLMRouter = Depends(get_llm_router),
    settings: Settings = Depends(get_settings),
):
    """Staged study guide, streamed as SSE: stage, section (each finished stage), then done or error.
    Costs about five LLM calls, so it is much heavier than a summary. The result is saved like a summary."""
    level = req.level or user.level

    async def events() -> AsyncIterator[str]:
        async with maker() as session:
            async for name, data in run_guide(session, user.id, llm, embedder, document_ids=req.document_ids,
                                              level=level, refresh=req.refresh,
                                              min_similarity=settings.chat_min_similarity):
                yield _sse(name, data)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
