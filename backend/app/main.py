from contextlib import asynccontextmanager

import asyncio
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.middleware import REQUEST_ID_HEADER, BodyLimitMiddleware, RateLimitMiddleware, RequestContextMiddleware, request_id_of
from app.db import get_sessionmaker
from app.routers import chat, documents, flashcards, focus, global_search, guides, highlights, keys, library, me, notes, plans, progress, quizzes, search, shares, study_sessions, summaries, today
from app.ingestion.embedder import get_embedder
from app.seed import seed_plans


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with get_sessionmaker()() as session:
        await seed_plans(session)
    warm = asyncio.create_task(_warm_embedder())  # in the background: startup is not delayed
    yield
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
                   allow_headers=["Authorization", "Content-Type", REQUEST_ID_HEADER], allow_credentials=False,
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
app.include_router(me.router)
app.include_router(documents.router)
app.include_router(search.router)
app.include_router(chat.router)
app.include_router(quizzes.router)
app.include_router(flashcards.router)
app.include_router(summaries.router)
app.include_router(guides.router)
app.include_router(progress.router)
app.include_router(notes.router)
app.include_router(plans.router)
app.include_router(focus.router)
app.include_router(global_search.router)
app.include_router(keys.router)
app.include_router(shares.router)
app.include_router(today.router)
app.include_router(highlights.router)
app.include_router(library.router)
app.include_router(study_sessions.router)


@app.get("/health")
async def health():
    return {"status": "ok"}
