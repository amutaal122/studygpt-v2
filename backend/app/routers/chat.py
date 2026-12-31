import json
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth import get_current_user
from app.chat.service import ChatRequest, run_chat, start_conversation
from app.chat.suggest import NotFound, get_suggestions
from app.llm.base import AllProvidersUnavailable
from app.config import Settings, get_settings
from app.db import get_session, get_sessionmaker
from app.entitlements import require_feature
from app.ingestion.embedder import Embedder
from app.llm.byo import user_router
from app.llm.factory import get_router
from app.llm.router import LLMRouter
from app.models import Conversation, Message, User
from app.routers.search import get_query_embedder

router = APIRouter(tags=["chat"])


def get_stream_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """The stream outlives the request-scoped session, so it opens its own. Overridable in tests."""
    return get_sessionmaker()


async def get_llm_router(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session),
                         settings: Settings = Depends(get_settings)) -> LLMRouter:
    """The student's own keys when they saved any (see app/llm/byo.py), otherwise the shared free providers."""
    own = await user_router(session, user.id, settings)
    if own is not None:
        return own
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
    verification: dict | None = None
    feedback: str | None = None
    created_at: object


@router.get("/conversations", response_model=list[ConversationOut])
async def list_conversations(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = await session.execute(select(Conversation).where(Conversation.user_id == user.id)
                                 .order_by(Conversation.updated_at.desc()).limit(100))
    return rows.scalars().all()


class ConversationPatch(BaseModel):
    title: str

    @field_validator("title")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = " ".join(v.split())  # collapse whitespace and newlines
        if not v:
            raise ValueError("Title cannot be empty")
        if len(v) > 200:
            raise ValueError("Title is too long (200 characters max)")
        return v


async def _own_conversation(session: AsyncSession, conversation_id: str, user: User) -> Conversation:
    conv = await session.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id:  # same 404 for missing and foreign
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return conv


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
async def rename_conversation(conversation_id: str, body: ConversationPatch,
                              user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    conv = await _own_conversation(session, conversation_id, user)
    # Setting updated_at explicitly overrides the column's onupdate: a rename must not reorder the list.
    await session.execute(update(Conversation).where(Conversation.id == conv.id)
                          .values(title=body.title, updated_at=Conversation.updated_at))
    await session.commit()
    await session.refresh(conv)
    return conv


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: str, user: User = Depends(get_current_user),
                              session: AsyncSession = Depends(get_session)):
    """Delete a conversation and its messages (FK cascade). Token usage already spent stays in the ledger."""
    conv = await _own_conversation(session, conversation_id, user)
    await session.delete(conv)
    await session.commit()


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


class FeedbackIn(BaseModel):
    rating: Literal["up", "wrong", "unclear", "off_source", "other"] | None  # None takes a rating back


@router.put("/messages/{message_id}/feedback", status_code=status.HTTP_204_NO_CONTENT)
async def rate_answer(message_id: str, body: FeedbackIn, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    """The student's verdict on one of their own answers. It is deleted and exported with the conversation."""
    message = (await session.execute(
        select(Message).join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.id == message_id, Conversation.user_id == user.id,
               Message.role == "assistant"))).scalar_one_or_none()  # refusals too: a wrong one is worth knowing
    if message is None:  # same 404 for missing, foreign and the student's own messages
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    message.feedback = body.rating
    await session.commit()
