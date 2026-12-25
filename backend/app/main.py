from contextlib import asynccontextmanager

import asyncio
import logging

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.cors import CORSMiddleware

from app.auth import require_student
from app.config import Settings, get_settings
from app.middleware import REQUEST_ID_HEADER, BodyLimitMiddleware, RateLimitMiddleware, RequestContextMiddleware, request_id_of
from app.db import get_sessionmaker
from app.routers import chat, coach, documents, flashcards, focus, global_search, guides, highlights, keys, library, me, notes, plans, progress, quizzes, search, session, shares, study_sessions, summaries, today
from app.ingestion.embedder import get_embedder
from app.ingestion.inline import InlineIngestion
from app.library.daily import DailyRefresh, enabled as daily_refresh_enabled
from app.seed import seed_plans


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with get_sessionmaker()() as session:
        await seed_plans(session)
    warm = asyncio.create_task(_warm_embedder())  # in the background: startup is not delayed
    s = get_settings()
    inline = InlineIngestion(get_sessionmaker(), s) if s.ingestion_mode == "inline" else None
    if inline:
        app.state.ingestion = inline
        await inline.start()
    daily = DailyRefresh(get_sessionmaker(), s, inline.embed_lock) if inline and daily_refresh_enabled(s) else None
    if daily:
        daily.start()
    yield
    if daily:
        await daily.stop()
    if inline:
        await inline.stop()
    warm.cancel()


async def _warm_embedder() -> None:
    """Load the embedding model at startup so the first chat after a restart is not slow."""
    s = get_settings()
    if s.embedder_backend == "hash":
        return
    try:
        await asyncio.to_thread(get_embedder, s.embedder_backend, s.embedder_model, s.embedding_dim,
                                s.embedder_truncate_dim, s.embedder_max_seq_length)
        logging.getLogger("studygpt").info("embedding model ready")
    except Exception as e:  # noqa: BLE001  the first request will try again and report the error
        logging.getLogger("studygpt").warning("embedding model warm-up failed: %s", type(e).__name__)


app = FastAPI(title="StudyGPT v2", lifespan=lifespan)
# Compress JSON (summaries, plans, decks). Starlette never compresses text/event-stream, so chat streams stay live.
app.add_middleware(GZipMiddleware, minimum_size=1000)
# Added last = outermost. CORS wraps the rest so a 413 or 429 still carries CORS headers and the browser can read it.
app.add_middleware(RateLimitMiddleware)
app.add_middleware(BodyLimitMiddleware)
app.add_middleware(RequestContextMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_methods=["*"],
                   allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER], allow_credentials=True,  # the sign-in cookie; origins are listed, never "*"
                   
                   expose_headers=[REQUEST_ID_HEADER, "Retry-After", "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset"])


@app.exception_handler(IntegrityError)
async def _conflict(request: Request, exc: IntegrityError):
    """Two requests raced for the same row, or one broke a database rule: say so plainly instead of a 500."""
    logging.getLogger("studygpt").warning("integrity error [%s]: %s", request_id_of(request.scope), type(exc.orig).__name__)
    return JSONResponse({"detail": "That conflicts with something that already exists. Please refresh and try again."}, status_code=409)


@app.exception_handler(DataError)
async def _bad_data(request: Request, exc: DataError):
    """A value the database cannot store (for example a NUL character in text, or a number out of range)."""
    logging.getLogger("studygpt").warning("data error [%s]: %s", request_id_of(request.scope), type(exc.orig).__name__)
    return JSONResponse({"detail": "Some of what you sent contains characters or values that cannot be saved."}, status_code=422)


@app.exception_handler(Exception)
async def _unexpected(request: Request, exc: Exception):
    """Never show internals. The request id lets the problem be found in the logs."""
    rid = request_id_of(request.scope)
    logging.getLogger("studygpt").error("unhandled %s [%s]", type(exc).__name__, rid, exc_info=exc)
    return JSONResponse({"detail": "Something went wrong on our side. Please try again.", "request_id": rid},
                        status_code=500, headers={REQUEST_ID_HEADER: rid or ""})
# These mix open and students-only routes, so they guard themselves route by route.
app.include_router(flashcards.public_router)
app.include_router(me.router)
app.include_router(session.router)  # signing in: open by nature
app.include_router(shares.router)
for _module in (documents, search, chat, quizzes, flashcards, summaries, guides, progress, notes,
                plans, focus, global_search, keys, today, highlights, library, study_sessions, coach):
    app.include_router(_module.router, dependencies=[Depends(require_student)])


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/access")
async def access(settings: Settings = Depends(get_settings)):
    """Public: lets the sign-in page state the rule before anyone enters an address."""
    return {"students_only": settings.students_only}
