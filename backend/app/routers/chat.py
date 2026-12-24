import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth import get_current_user
from app.chat.service import ChatRequest, run_chat, start_conversation
from app.chat.suggest import NotFound, get_suggestions
from app.llm.base import AllProvidersUnavailable
from app.config import Settings, get_settings
from app.db import get_session, get_sessionmaker
from app.entitlements import require_feature
from app.ingestion.embedder import Embedder
from app.llm.factory import get_router
from app.llm.router import LLMRouter
from app.models import Conversation, Message, User
from app.routers.search import get_query_embedder

router = APIRouter(tags=["chat"])


def get_stream_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """The stream outlives the request-scoped session, so it opens its own. Overridable in tests."""
    return get_sessionmaker()


def get_llm_router(settings: Settings = Depends(get_settings)) -> LLMRouter:
    r = get_router(settings)
    if not r.providers:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "No LLM provider is configured (set STUDYGPT_GROQ_API_KEY, STUDYGPT_GEMINI_API_KEY "
                            "or STUDYGPT_OPENROUTER_API_KEY).")
    return r


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(
    req: ChatRequest,
    user: User = Depends(require_feature("chat")),
    maker: async_sessionmaker[AsyncSession] = Depends(get_stream_sessionmaker),
    embedder: Embedder = Depends(get_query_embedder),
    llm: LLMRouter = Depends(get_llm_router),
    settings: Settings = Depends(get_settings),
):
    """Streamed (SSE) tutor answer. Events: meta, token (many), then done or error."""
    req.level = req.level or user.level  # fall back to the saved default level
    conversation_id, history = await start_conversation(maker, user.id, req, settings.chat_history_messages)

    async def events() -> AsyncIterator[str]:
        async for name, data in run_chat(maker=maker, user_id=user.id, conversation_id=conversation_id,
                                         history=history, req=req, embedder=embedder, router=llm,
                                         settings=settings):
            yield _sse(name, data)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    updated_at: object


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    role: str
    content: str
    kind: str
    citations: list
    suggestions: list | None = None
    created_at: object


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = await session.execute(select(Conversation).where(Conversation.user_id == user.id)
                                 .order_by(Conversation.updated_at.desc()).limit(100))
    return rows.scalars().all()


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageOut])
async def conversation_messages(conversation_id: str, user: User = Depends(get_current_user),
                                session: AsyncSession = Depends(get_session)):
    conv = await session.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id:  # same 404 for missing and foreign
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    rows = await session.execute(select(Message).where(Message.conversation_id == conv.id)
                                 .order_by(Message.created_at))
    return rows.scalars().all()


@router.post("/conversations/{conversation_id}/messages/{message_id}/suggestions")
async def message_suggestions(conversation_id: str, message_id: str,
                              user: User = Depends(require_feature("chat")),
                              session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_llm_router)):
    """Three likely follow-up questions for an answer. Generated once, then saved with the message."""
    try:
        qs = await get_suggestions(session, user.id, llm, conversation_id, message_id, level=user.level)
    except NotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    except AllProvidersUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI service is busy. Please try again in a minute.")
    return {"questions": qs}
