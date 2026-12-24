from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import get_sessionmaker
from app.routers import chat, documents, flashcards, focus, global_search, guides, keys, me, notes, plans, progress, quizzes, search, shares, summaries
from app.seed import seed_plans


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with get_sessionmaker()() as session:
        await seed_plans(session)
    yield


app = FastAPI(title="StudyGPT v2", lifespan=lifespan)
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


@app.get("/health")
async def health():
    return {"status": "ok"}
