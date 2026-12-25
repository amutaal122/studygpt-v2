"""Chat orchestration: scope checks -> retrieval -> grounded prompt -> streamed answer -> validated citations.

Events yielded (name, data): meta, token*, done | error. Order: meta first, then tokens, then (checking,) done or error.
"""

import logging
from collections.abc import AsyncIterator
from typing import Literal

import anyio
from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.chat import language
from app.chat.checker import verify
from app.chat.prompt import BUSY, GREETING_REPLY, NOT_FOUND, build_messages, canonical_citations, check_citations
from app.chat.scope import is_greeting
from app.config import Settings
from app.entitlements import record_usage
from app.ingestion.embedder import Embedder
from app.library.search import library_search
from app.levels import AnswerMode, Level
from app.llm.base import AllProvidersUnavailable, ProviderError, Usage
from app.llm.complete import Completion
from app.llm.router import LLMRouter, Started
from app.models import Conversation, Document, Message
from app.retrieval import Hit, SearchResult, hybrid_search

log = logging.getLogger("studygpt.chat")

NO_DOCS = "You don't have any processed documents yet. Upload one first, or ask a general study question."


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    document_ids: list[str] | None = Field(default=None, max_length=20)
    # Where answers come from. (`mode` below is the answer style, chosen with slash commands in the UI.)
    grounding: Literal["auto", "sources", "general"] = "auto"
    mode: AnswerMode = "tutor"  # slash-command answer style: simple, steps, exam, socratic
    level: Level | None = None  # None = the user's saved default level, if any
    use_library: bool = False  # also answer from the shared open-licensed library


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)  # rough; Urdu/Arabic text tokenizes to more tokens per character


def retrieval_is_weak(result: SearchResult, min_similarity: float) -> bool:
    """Refuse instead of guessing: nothing found, or the best semantic match is low AND no keyword match."""
    if not result.hits:
        return True
    if any("fulltext" in h.matched_by for h in result.hits):
        return False
    return result.top_similarity is None or result.top_similarity < min_similarity


LIBRARY_TOP_K = 4


def _source_info(n: int, h: Hit) -> dict:
    if getattr(h, "source_slug", ""):  # a shared library source: the UI links it by title and url
        return {"n": n, "document_id": None, "filename": h.title, "page": None, "heading": h.heading,
                "snippet": h.text[:200], "similarity": h.similarity, "library": True, "title": h.title,
                "url": h.url, "license": h.license, "attribution": h.attribution}
    return {"n": n, "document_id": h.document_id, "filename": h.filename, "page": h.page,
            "heading": h.heading, "snippet": h.text[:200], "similarity": h.similarity}


async def start_conversation(maker: async_sessionmaker[AsyncSession], user_id: str, req: ChatRequest,
                             history_n: int) -> tuple[str, list[tuple[str, str]]]:
    """Create or load the conversation (404 for someone else's), return prior messages, save the user message."""
    async with maker() as s:
        if req.conversation_id:
            conv = await s.get(Conversation, req.conversation_id)
            if conv is None or conv.user_id != user_id:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
            rows = (await s.execute(
                select(Message.role, Message.content)
                .where(Message.conversation_id == conv.id, Message.kind != "error")
                .order_by(Message.created_at.desc()).limit(history_n)
            )).all()
            history = [(r, c) for r, c in reversed(rows)]
        else:
            conv = Conversation(user_id=user_id, title=req.message.strip()[:60])
            s.add(conv)
            await s.flush()
            history = []
        s.add(Message(conversation_id=conv.id, role="user", content=req.message))
        conv.updated_at = func.now()
        await s.commit()
        return conv.id, history


async def _has_ready_docs(s: AsyncSession, user_id: str) -> bool:
    n = (await s.execute(select(func.count(Document.id)).where(
        Document.user_id == user_id, Document.status == "ready"))).scalar_one()
    return n > 0


async def run_chat(*, maker: async_sessionmaker[AsyncSession], user_id: str, conversation_id: str,
                   history: list[tuple[str, str]], req: ChatRequest, embedder: Embedder, router: LLMRouter,
                   settings: Settings) -> AsyncIterator[tuple[str, dict]]:
    async with maker() as s:
        async def save(content: str, kind: str, citations: list, model: str | None, tin: int, tout: int) -> str:
            m = Message(conversation_id=conversation_id, role="assistant", content=content, citations=citations,
                        kind=kind, model=model, tokens_in=tin, tokens_out=tout)
            s.add(m)
            await s.commit()
            return m.id

        def meta(mode: str, hits: list[Hit], top: float | None) -> tuple[str, dict]:
            return "meta", {"conversation_id": conversation_id, "grounding": mode, "top_similarity": top,
                            "sources": [_source_info(n, h) for n, h in enumerate(hits, start=1)]}

        async def canned(text: str, kind: str, mode: str, hits: list[Hit], top: float | None):
            yield meta(mode, hits, top)
            yield "token", {"text": text}
            mid = await save(text, kind, [], None, 0, 0)
            yield "done", {"message_id": mid, "kind": kind, "citations": [], "invalid_citations": [],
                           "usage": {"tokens_in": 0, "tokens_out": 0, "estimated": False}, "model": None}

        # 1) Greetings and thanks: no retrieval, no LLM, no quota.
        if is_greeting(req.message):
            async for ev in canned(GREETING_REPLY, "greeting", "none", [], None):
                yield ev
            return

        # 2) Mode: ground in the student's documents when they have any (or chose some), else general study help.
        mode = req.grounding
        if mode == "auto":
            mode = "sources" if (req.document_ids or await _has_ready_docs(s, user_id)) else "general"

        hits: list[Hit] = []
        top: float | None = None
        lib_hits: list[Hit] = []
        lib_top: float | None = None
        if req.use_library and req.grounding != "general":
            lib = await library_search(s, req.message, embedder, limit=LIBRARY_TOP_K)
            if not retrieval_is_weak(lib, settings.chat_min_similarity):
                lib_hits, lib_top = lib.hits, lib.top_similarity
                if mode == "general":
                    mode = "sources"  # no documents of their own, but the library has a real answer
        if mode == "sources":
            has_docs = await _has_ready_docs(s, user_id)
            if not has_docs and not lib_hits:
                await record_usage(s, user_id, "chat", embedder.name, 0, 0)
                async for ev in canned(NO_DOCS, "refusal", mode, [], None):
                    yield ev
                return
            if has_docs:
                result = await hybrid_search(s, user_id, req.message, embedder, document_ids=req.document_ids,
                                             limit=settings.chat_top_k)
                hits, top = result.hits, result.top_similarity
                if retrieval_is_weak(result, settings.chat_min_similarity):
                    if not lib_hits:
                        await record_usage(s, user_id, "chat", embedder.name, 0, 0)  # still counts toward the daily cap
                        async for ev in canned(language.NOT_FOUND.get(language.detect(req.message) or "", NOT_FOUND), "refusal", mode, hits, top):
                            yield ev
                        return
                    hits, top = [], None  # weak in their documents: answer from the library alone
            if lib_hits:
                hits = hits + lib_hits
                top = top if top is not None else lib_top

        # 3) Grounded (or general) answer from the free-provider router.
        messages = build_messages(req.message, hits, history, use_sources=(mode == "sources"), level=req.level,
                                 mode=req.mode, library=bool(lib_hits))
        yield meta(mode, hits, top)

        parts: list[str] = []
        usage: Usage | None = None
        model = None
        finished = False
        try:
            try:
                async for item in router.stream(messages, max_tokens=settings.chat_max_tokens):
                    if isinstance(item, Started):
                        model = f"{item.provider}/{item.model}"
                    elif isinstance(item, Usage):
                        usage = item
                    else:
                        parts.append(item)
                        yield "token", {"text": item}
            except AllProvidersUnavailable:
                mid = await save(BUSY, "error", [], None, 0, 0)
                finished = True
                yield "error", {"code": "llm_unavailable", "message": BUSY, "message_id": mid}
                return
            except ProviderError as e:
                partial = "".join(parts)
                log.warning("chat: provider failed mid-stream: %s", e)
                mid = await save(partial or BUSY, "error", [], model, 0, 0)
                finished = True
                yield "error", {"code": "llm_failed", "message": "The answer was interrupted. Please retry.",
                                "partial": bool(partial), "message_id": mid}
                return

            answer = canonical_citations("".join(parts))
            check = check_citations(answer, len(hits)) if mode == "sources" else check_citations("", 0)
            cited = [_source_info(n, hits[n - 1]) for n in check.used]
            if usage is None:
                prompt_chars = sum(len(m["content"]) for m in messages)
                usage = Usage(estimate_tokens("x" * prompt_chars), estimate_tokens(answer), estimated=True)
            await record_usage(s, user_id, "chat", model or "unknown", usage.tokens_in, usage.tokens_out)
            mid = await save(answer, "answer", cited, model, usage.tokens_in, usage.tokens_out)
            finished = True
            done = {"message_id": mid, "kind": "answer", "citations": cited, "invalid_citations": check.invalid,
                    "model": model, "usage": {"tokens_in": usage.tokens_in, "tokens_out": usage.tokens_out,
                                              "estimated": usage.estimated}}
            if settings.chat_checker_enabled and cited:  # the answer is saved already: leaving now loses nothing
                yield "checking", {"message_id": mid, "citations": cited}
                calls: list[Completion] = []
                try:
                    verdict = await verify(answer, hits, messages, tutor=router,
                                           checker=router.avoiding((model or "").split("/", 1)[0]), calls=calls,
                                           max_tokens=settings.chat_max_tokens, timeout_s=settings.chat_checker_timeout_s)
                finally:
                    with anyio.CancelScope(shield=True):  # a closed tab cancels us: still meter what was used
                        for c in calls:
                            await record_usage(s, user_id, "verify", c.model, c.usage.tokens_in, c.usage.tokens_out)
                changes: dict = {"verification": verdict.public()}
                if verdict.revised:
                    check = check_citations(verdict.text, len(hits))
                    cited = [_source_info(n, hits[n - 1]) for n in check.used]
                    changes |= {"content": verdict.text, "citations": cited}
                    done["invalid_citations"] = check.invalid
                await s.execute(update(Message).where(Message.id == mid).values(**changes))
                await s.commit()
                done |= changes
            if mode == "sources" and not cited:
                done["warning"] = "uncited"  # answer made no valid citation: UI should caution the student
            yield "done", done
        finally:
            if not finished and parts:  # client disconnected mid-answer: keep what was generated
                partial = "".join(parts)
                est = Usage(estimate_tokens("x" * sum(len(m["content"]) for m in messages)),
                            estimate_tokens(partial), estimated=True)
                with anyio.CancelScope(shield=True):  # the disconnect cancels this task; without a shield these writes are lost
                    await record_usage(s, user_id, "chat", model or "unknown", est.tokens_in, est.tokens_out)
                    await save(partial, "error", [], model, est.tokens_in, est.tokens_out)
