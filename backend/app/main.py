from contextlib import asynccontextmanager

import asyncio
import logging

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import get_sessionmaker
from app.routers import chat, documents, flashcards, focus, global_search, guides, keys, me, notes, plans, progress, quizzes, search, shares, summaries, today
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
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_methods=["*"],
                   allow_headers=["Authorization", "Content-Type"], allow_credentials=False)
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


@app.get("/health")
async def health():
    return {"status": "ok"}
