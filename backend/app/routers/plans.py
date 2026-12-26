import logging
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import studytime
from app.auth import get_current_user
from app.chat.prompt import format_sources
from app.db import get_session
from app.entitlements import record_usage, require_feature
from app.llm.base import AllProvidersUnavailable, ProviderError
from app.llm.complete import complete
from app.llm.router import LLMRouter
from app.models import Document, StudyPlan, User
from app.plan.schedule import MAX_TOPICS, TOPIC_SYSTEM, Topic, build_schedule, clean_topics, parse_topics
from app.quiz.generate import NoContent
from app.retrieval import Hit
from app.routers.chat import get_llm_router
from app.summary.generate import select_for_summary

log = logging.getLogger("studygpt.plan")
router = APIRouter(prefix="/plans", tags=["plans"])

MAX_PLANS = 20
MAX_DAYS = 180


def _today() -> date:
    return studytime.today()


class PlanRequest(BaseModel):
    title: str = Field(default="Exam revision", max_length=200)
    exam_date: date
    minutes_per_day: int = Field(default=60, ge=15, le=600)
    document_ids: list[str] | None = Field(default=None, max_length=20)
    topics: list[str] | None = Field(default=None, max_length=MAX_TOPICS)  # skip the model: use these topics

    @field_validator("title")
    @classmethod
    def _t(cls, v: str) -> str:
        return " ".join(v.split())[:200] or "Exam revision"


class TaskPatch(BaseModel):
    done: bool


def _progress(p: StudyPlan) -> dict:
    tasks = [t for d in p.days for t in d["tasks"]]
    return {"done": sum(t["done"] for t in tasks), "total": len(tasks)}


def _out(p: StudyPlan, full: bool = True) -> dict:
    today = _today()
    out = {"id": p.id, "title": p.title, "exam_date": p.exam_date.isoformat(), "days_left": (p.exam_date - today).days,
           "minutes_per_day": p.minutes_per_day, "progress": _progress(p), "created_at": p.created_at}
    if full:
        out.update({"topics": p.topics, "document_ids": list(p.document_ids), "days": p.days, "today": today.isoformat()})
    return out


async def _own(session: AsyncSession, user: User, plan_id: str) -> StudyPlan:
    p = await session.get(StudyPlan, plan_id)
    if p is None or p.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found")
    return p


async def _topics_from_documents(session: AsyncSession, user: User, llm: LLMRouter,
                                 document_ids: list[str] | None) -> list[Topic]:
    chunks, _total, _shas = await select_for_summary(session, user.id, document_ids)
    hits = [Hit(chunk_id=c.chunk_id, document_id=c.document_id, filename=c.filename, page=c.page, heading=c.heading,
                text=c.text, score=1.0, similarity=None) for c in chunks]
    c = await complete(llm, [{"role": "system", "content": TOPIC_SYSTEM.format(max_topics=MAX_TOPICS, sources=format_sources(hits))},
                             {"role": "user", "content": "List the topics."}], max_tokens=600, temperature=0.2)
    await record_usage(session, user.id, "plan", c.model, c.usage.tokens_in, c.usage.tokens_out)
    return parse_topics(c.text)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_plan(req: PlanRequest, user: User = Depends(require_feature("summary")),
                      session: AsyncSession = Depends(get_session), llm: LLMRouter = Depends(get_llm_router)):
    """A day-by-day plan from today to the exam. Topics are the student's own, or found in their documents."""
    today = _today()
    if req.exam_date <= today:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The exam date must be in the future.")
    if req.exam_date > today + timedelta(days=MAX_DAYS):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Plans cover at most {MAX_DAYS} days.")
    if (await session.scalar(select(func.count(StudyPlan.id)).where(StudyPlan.user_id == user.id))) >= MAX_PLANS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"You can keep up to {MAX_PLANS} plans. Delete some to add more.")

    topics = clean_topics(req.topics) if req.topics else []
    if not topics:
        try:
            topics = await _topics_from_documents(session, user, llm, req.document_ids)
        except NoContent:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                                "Add your topics, or upload a document and wait until it is ready.")
        except (AllProvidersUnavailable, ProviderError):
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The AI service is busy. Please try again in a minute.")
        if not topics:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not find topics in your documents. Add them yourself or try again.")

    document_ids = list(dict.fromkeys(req.document_ids or []))
    if document_ids:  # keep only the student's own
        owned = set((await session.scalars(select(Document.id).where(
            Document.user_id == user.id, Document.id.in_(document_ids)))).all())
        document_ids = [d for d in document_ids if d in owned]

    days = build_schedule(topics, today, req.exam_date, req.minutes_per_day)
    p = StudyPlan(user_id=user.id, title=req.title, exam_date=req.exam_date, minutes_per_day=req.minutes_per_day,
                  document_ids=document_ids, topics=[{"name": t.name, "weight": t.weight} for t in topics],
                  days=days)
    session.add(p)
    await session.commit()
    await session.refresh(p)
    return _out(p)


@router.get("")
async def list_plans(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(StudyPlan).where(StudyPlan.user_id == user.id)
                                  .order_by(StudyPlan.exam_date).limit(MAX_PLANS))).scalars().all()
    return [_out(p, full=False) for p in rows]


@router.get("/{plan_id}")
async def get_plan(plan_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    return _out(await _own(session, user, plan_id))


@router.patch("/{plan_id}/tasks/{task_id}")
async def set_task(plan_id: str, task_id: str, body: TaskPatch, user: User = Depends(get_current_user),
                   session: AsyncSession = Depends(get_session)):
    p = await _own(session, user, plan_id)
    if not any(t["id"] == task_id for d in p.days for t in d["tasks"]):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    days = [{**d, "tasks": [{**t, "done": body.done} if t["id"] == task_id else t for t in d["tasks"]]} for d in p.days]
    p.days = days  # new list so the JSON column change is detected
    await session.commit()
    await session.refresh(p)
    return _out(p)


@router.delete("/{plan_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_plan(plan_id: str, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    await session.delete(await _own(session, user, plan_id))
    await session.commit()
