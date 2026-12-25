from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.entitlements import record_usage, require_feature
from app.llm.base import AllProvidersUnavailable, ProviderError
from app.llm.complete import complete
from app.llm.router import LLMRouter
from app.models import Note, User
from app.notes.assist import Action, build_messages
from app.chat import study_gate
from app.config import Settings, get_settings
from app.routers.chat import get_llm_router

router = APIRouter(prefix="/notes", tags=["notes"])

MAX_NOTES = 500
MAX_CONTENT = 100_000


def _title(v: str) -> str:
    v = " ".join(v.split())[:200]
    return v or "Untitled"


class NoteCreate(BaseModel):
    title: str = Field(default="Untitled", max_length=400)
    content: str = Field(default="", max_length=MAX_CONTENT)

    _t = field_validator("title")(lambda cls, v: _title(v))


class NotePatch(BaseModel):
    title: str | None = Field(default=None, max_length=400)
    content: str | None = Field(default=None, max_length=MAX_CONTENT)
    pinned: bool | None = None

    @field_validator("title")
    @classmethod
    def _t(cls, v):
        return None if v is None else _title(v)


class NoteCardsRequest(BaseModel):
    n_cards: int = Field(default=10, ge=3, le=30)


class AssistRequest(BaseModel):
    action: Action
    text: str = Field(min_length=1, max_length=4000)
    instruction: str | None = Field(default=None, max_length=200)


def _out(n: Note, full: bool = True) -> dict:
    out = {"id": n.id, "title": n.title, "pinned": n.pinned, "updated_at": n.updated_at, "created_at": n.created_at}
    out.update({"content": n.content} if full else {"preview": " ".join(n.content.split())[:120]})
    return out


async def _own(session: AsyncSession, user: User, note_id: str) -> Note:
    n = await session.get(Note, note_id)
    if n is None or n.user_id != user.id:  # same 404 for missing and foreign
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Note not found")
    return n


TEMPLATES: list[dict] = [
    {"id": "cornell", "name": "Cornell Notes", "description": "Two-column format with cue/notes sections and summary",
     "content": "# Cornell Notes\n\n## Cues / Questions\n\n- \n\n## Notes\n\n\n\n---\n\n## Summary\n\n"},
    {"id": "outline", "name": "Outline", "description": "Hierarchical bullet structure with main topics and subtopics",
     "content": "# Outline\n\n## I. Main Topic\n\n- A. Subtopic\n  - 1. Detail\n  - 2. Detail\n- B. Subtopic\n\n## II. Main Topic\n\n- A. Subtopic\n  - 1. Detail\n"},
    {"id": "lecture", "name": "Lecture Notes", "description": "Date, topic, key points, questions, summary sections",
     "content": "# Lecture Notes\n\n**Date:** \n**Topic:** \n**Instructor:** \n\n## Key Points\n\n1. \n2. \n3. \n\n## Questions\n\n- \n\n## Summary\n\n"},
    {"id": "study-guide", "name": "Study Guide", "description": "Topic, key concepts, definitions, practice questions sections",
     "content": "# Study Guide\n\n**Subject:** \n**Exam date:** \n\n## Key Concepts\n\n- \n\n## Definitions\n\n| Term | Definition |\n|------|------------|\n|      |            |\n\n## Practice Questions\n\n1. \n2. \n"},
    {"id": "comparison", "name": "Comparison", "description": "Side-by-side comparison table in markdown",
     "content": "# Comparison\n\n## Topic A vs Topic B\n\n| Aspect | Topic A | Topic B |\n|--------|---------|--------|\n| Feature |         |        |\n| Pros |         |        |\n| Cons |         |        |\n\n## Key Differences\n\n- \n\n## Conclusion\n\n"},
    {"id": "problem-solution", "name": "Problem-Solution", "description": "Problem statement, approach, solution, reflection",
     "content": "# Problem-Solution\n\n## Problem Statement\n\n\n\n## Approach\n\n1. \n2. \n\n## Solution\n\n\n\n## Reflection\n\n- What worked: \n- What I'd do differently: \n- Key takeaway: \n"},
]
_TEMPLATES_BY_ID = {t["id"]: t for t in TEMPLATES}


class FromTemplateRequest(BaseModel):
    template_id: str
    title: str = Field(max_length=400)
    _t = field_validator("title")(lambda cls, v: _title(v))


@router.get("/templates")
async def list_templates(user: User = Depends(get_current_user)):
    return TEMPLATES


@router.post("/from-template", status_code=status.HTTP_201_CREATED)
async def create_from_template(req: FromTemplateRequest, user: User = Depends(get_current_user),
                               session: AsyncSession = Depends(get_session)):
    tpl = _TEMPLATES_BY_ID.get(req.template_id)
    if tpl is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
    if (await session.scalar(select(func.count(Note.id)).where(Note.user_id == user.id))) >= MAX_NOTES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"You can keep up to {MAX_NOTES} notes. Delete some to add more.")
    n = Note(user_id=user.id, title=req.title, content=tpl["content"])
    session.add(n)
    await session.commit()
    await session.refresh(n)
    return _out(n)


@router.get("")
async def list_notes(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = await session.execute(select(Note).where(Note.user_id == user.id).order_by(Note.pinned.desc(), Note.updated_at.desc()).limit(MAX_NOTES))
    return [_out(n, full=False) for n in rows.scalars().all()]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_note(req: NoteCreate, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    if (await session.scalar(select(func.count(Note.id)).where(Note.user_id == user.id))) >= MAX_NOTES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"You can keep up to {MAX_NOTES} notes. Delete some to add more.")
    n = Note(user_id=user.id, title=req.title, content=req.content)
    session.add(n)
    await session.commit()
    await session.refresh(n)
    return _out(n)


@router.get("/{note_id}")
async def get_note(note_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    return _out(await _own(session, user, note_id))


@router.patch("/{note_id}")
async def update_note(note_id: str, req: NotePatch, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    n = await _own(session, user, note_id)
    if req.title is not None:
        n.title = req.title
    if req.content is not None:
        n.content = req.content
    if req.pinned is not None:
        n.pinned = req.pinned
    await session.commit()
    await session.refresh(n)
    return _out(n)


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(note_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    await session.delete(await _own(session, user, note_id))
    await session.commit()


async def _require_study(session: AsyncSession, user: User, llm: LLMRouter, req: AssistRequest) -> None:
    calls: list = []
    message = f"In my study notes, {req.action} this: {req.text}"
    if req.instruction:
        message += f"\nAlso: {req.instruction}"
    try:
        label = await study_gate.classify(llm, message, [], calls)
    except study_gate.GateUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, study_gate.UNAVAILABLE)
    finally:
        for c in calls:
            await record_usage(session, user.id, "gate", c.model, c.usage.tokens_in, c.usage.tokens_out)
    if label != "study":
        texts = study_gate.NEEDS_HELP if label == "needs_help" else study_gate.OFF_TOPIC
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, study_gate.in_language(texts, req.text))


@router.post("/{note_id}/assist")
async def assist(note_id: str, req: AssistRequest, user: User = Depends(require_feature("chat")),
                 session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_llm_router),
                 settings: Settings = Depends(get_settings)):
    """Suggest new text for a selection of the note. Nothing is saved: the student accepts or dismisses it."""
    await _own(session, user, note_id)
    # only these can produce something new; the others just tidy what the student already wrote
    if settings.study_only and (req.action in ("expand", "explain") or req.instruction):
        await _require_study(session, user, llm, req)
    try:
        c = await complete(llm, build_messages(req.action, req.text, req.instruction, user.level),
                           max_tokens=1400, temperature=0.3)
    except (AllProvidersUnavailable, ProviderError):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI service is busy. Please try again in a minute.")
    await record_usage(session, user.id, "notes", c.model, c.usage.tokens_in, c.usage.tokens_out)
    text = c.text.strip()
    if not text:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The AI returned nothing. Please try again.")
    return {"action": req.action, "text": text}


MIN_NOTE_FOR_CARDS = 80  # characters: shorter notes cannot give meaningful cards


@router.post("/{note_id}/flashcards", status_code=status.HTTP_201_CREATED)
async def note_flashcards(note_id: str, req: NoteCardsRequest, user: User = Depends(require_feature("flashcards")),
                          session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_llm_router)):
    """Make a flashcard deck from the student's own note. Each card keeps a quote from the note."""
    from app.flashcards.generate import CardGenerationFailed, NoContent, generate_deck
    from app.routers.flashcards import _check_card_cap

    n = await _own(session, user, note_id)
    if len(n.content.strip()) < MIN_NOTE_FOR_CARDS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Write a bit more in this note first.")
    await _check_card_cap(session, user, req.n_cards)
    try:
        deck, cards = await generate_deck(session, user.id, llm, document_ids=None, n_cards=req.n_cards,
                                          level=user.level, note=(n.id, n.title, n.content))
    except NoContent:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Write a bit more in this note first.")
    except (AllProvidersUnavailable, ProviderError):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI service is busy. Please try again in a minute.")
    except CardGenerationFailed:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not make reliable flashcards from this note. Try again.")
    return {"id": deck.id, "title": deck.title, "count": len(cards)}
