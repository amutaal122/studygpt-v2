"""Chat orchestration: scope checks -> retrieval -> grounded prompt -> streamed answer -> validated citations.

Events yielded (name, data): meta, token*, done | error. Order: meta first, then tokens, then (checking,) done or error.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal

import anyio
from fastapi import HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import studytime
from app.chat import language, study_gate
from app.chat.checker import verify
from app.chat.context import with_neighbours
from app.chat.followup import plan_search
from app.chat.prompt import BUSY, GREETING_REPLY, NOT_FOUND, build_messages, canonical_citations, check_citations, needs_thinking
from app.chat.scope import is_greeting
from app.config import Settings
from app.entitlements import record_usage
from app.ingestion.embedder import Embedder
from app.library.search import library_search
from app.levels import AnswerMode, Level
from app.llm.base import AllProvidersUnavailable, ProviderError, Usage
from app.llm.complete import Completion
from app.llm.router import LLMRouter, Started
from app.models import Conversation, Document, Message, UsageLedger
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
                .where(Message.conversation_id == conv.id, Message.kind.not_in(("error", "off_topic")))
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


OUTSIDE_NOTES = ("The student's documents do not cover this question. Begin with one short line, in the student's "
                 "language, saying this is not from their documents. Then answer from general knowledge.")

PAUSE_AFTER = 10  # off-topic messages in one day
PAUSE_FOR = timedelta(minutes=30)


async def _paused(s: AsyncSession, user_id: str) -> bool:
    """Counted in the usage ledger, so deleting a conversation does not reset it."""
    now = datetime.now(timezone.utc)
    count, last = (await s.execute(select(func.count(UsageLedger.id), func.max(UsageLedger.created_at)).where(
        UsageLedger.user_id == user_id, UsageLedger.feature == "off_topic",
        UsageLedger.created_at >= studytime.day_start(studytime.today())))).one()
    if count < PAUSE_AFTER:
        return False
    return now - (last if last.tzinfo else last.replace(tzinfo=timezone.utc)) < PAUSE_FOR


async def _exclude(s: AsyncSession, conversation_id: str, content: str, kind: str) -> None:
    """Keep a refused or unchecked message out of what later turns are answered from."""
    mid = (await s.execute(select(Message.id).where(
        Message.conversation_id == conversation_id, Message.role == "user", Message.content == content)
        .order_by(Message.created_at.desc()).limit(1))).scalar_one_or_none()
    if mid:
        await s.execute(update(Message).where(Message.id == mid).values(kind=kind))
        await s.commit()


@dataclass
class _Found:
    mode: str
    hits: list = field(default_factory=list)
    top: float | None = None
    lib_hits: list = field(default_factory=list)
    refusal: str | None = None  # set when there is nothing to answer from
    context: list = field(default_factory=list)  # `hits` with more surrounding text, for the models only
    outside_notes: bool = False  # their documents had nothing: answered from general knowledge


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

        # 2) Find what to answer from, while a separate model checks that this is a study message.
        async def search(query: str) -> _Found:
            mode = req.grounding
            if mode == "auto":  # ground in the student's documents when they have any (or chose some)
                mode = "sources" if (req.document_ids or await _has_ready_docs(s, user_id)) else "general"

            hits: list[Hit] = []
            top: float | None = None
            lib_hits: list[Hit] = []
            lib_top: float | None = None
            if req.use_library and req.grounding != "general":
                lib = await library_search(s, query, embedder, limit=LIBRARY_TOP_K)
                if not retrieval_is_weak(lib, settings.chat_min_similarity):
                    lib_hits, lib_top = lib.hits, lib.top_similarity
                    if mode == "general":
                        mode = "sources"  # no documents of their own, but the library has a real answer
            if mode == "sources":
                has_docs = await _has_ready_docs(s, user_id)
                if not has_docs and not lib_hits:
                    return _Found(mode, refusal=NO_DOCS)
                if has_docs:
                    result = await hybrid_search(s, user_id, query, embedder, document_ids=req.document_ids,
                                                 limit=settings.chat_top_k)
                    hits, top = result.hits, result.top_similarity
                    if retrieval_is_weak(result, settings.chat_min_similarity):
                        # Nothing chosen and nothing forced: answer from general knowledge, and say so.
                        if not lib_hits and req.grounding == "auto" and not req.document_ids:
                            return _Found("general", outside_notes=True)
                        if not lib_hits:
                            return _Found(mode, hits, top,
                                          refusal=language.NOT_FOUND.get(language.detect(req.message) or "", NOT_FOUND))
                        hits, top = [], None  # weak in their documents: answer from the library alone
                if lib_hits:
                    hits = hits + lib_hits
                    top = top if top is not None else lib_top
            return _Found(mode, hits, top, lib_hits)

        async def retrieve() -> _Found:
            plan = plan_search(req.message, history)  # a follow-up is searched together with its topic
            found = await search(plan.query)
            if not plan.supported([h.text for h in found.hits]):
                found = await search(req.message)  # it brought up something else: judge it on its own words
            if found.mode == "sources" and not found.refusal:
                found.context = await with_neighbours(s, user_id, found.hits)
            return found

        checks: list[Completion] = []

        async def check() -> str | None:
            if not settings.study_only:
                return None
            try:
                return await study_gate.classify(router, req.message, history, checks)
            except study_gate.GateUnavailable:
                return "unavailable"

        label, found = await asyncio.gather(check(), retrieve())
        for c in checks:
            await record_usage(s, user_id, "gate", c.model, c.usage.tokens_in, c.usage.tokens_out)

        if label == "unavailable":  # never answer a message nobody could check
            await _exclude(s, conversation_id, req.message, "error")
            yield meta("none", [], None)
            mid = await save(study_gate.UNAVAILABLE, "error", [], None, 0, 0)
            yield "error", {"code": "gate_unavailable", "message": study_gate.UNAVAILABLE, "message_id": mid}
            return
        if label is not None:
            reply = kind = None
            if label == "needs_help":  # comes first: a pause must never stand between a student and this
                reply, kind = study_gate.NEEDS_HELP, "needs_help"
            else:
                paused = await _paused(s, user_id)
                if label == "off_topic":
                    await _exclude(s, conversation_id, req.message, "off_topic")
                if paused:
                    reply, kind = study_gate.PAUSED, "off_topic" if label == "off_topic" else "paused"
                elif label == "off_topic":
                    await record_usage(s, user_id, "off_topic", checks[-1].model, 0, 0)
                    reply, kind = study_gate.OFF_TOPIC, "off_topic"
            if reply:
                async for ev in canned(study_gate.in_language(reply, req.message), kind, "none", [], None):
                    yield ev
                return

        mode, hits, top, lib_hits = found.mode, found.hits, found.top, found.lib_hits
        if found.refusal:
            await record_usage(s, user_id, "chat", embedder.name, 0, 0)  # still counts toward the daily cap
            async for ev in canned(found.refusal, "refusal", mode, hits, top):
                yield ev
            return

        # 3) Grounded (or general) answer from the free-provider router.
        open_ended = req.grounding == "auto" and not req.document_ids  # nothing chosen: general knowledge may fill gaps
        messages = build_messages(req.message, found.context, history, use_sources=(mode == "sources"), level=req.level,
                                 open_gap=open_ended,
                                 mode=req.mode, library=bool(lib_hits))
        if found.outside_notes:
            messages[0]["content"] += "\n\n" + OUTSIDE_NOTES
        yield meta(mode, hits, top)

        parts: list[str] = []
        usage: Usage | None = None
        model = None
        finished = False
        try:
            try:
                tutor, budget = router, settings.chat_max_tokens
                if needs_thinking(req.message, req.mode):  # thinking counts against max_tokens, so allow more
                    tutor, budget = router.deeper(), budget * 2
                async for item in tutor.stream(messages, max_tokens=budget):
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
                    verdict = await verify(answer, found.context, messages, tutor=router,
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
            if mode == "general":
                done["warning"] = "general"  # nothing of theirs was used: the UI says so, whatever the model wrote
            elif not cited:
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
