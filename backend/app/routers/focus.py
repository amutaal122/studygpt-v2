from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.models import FocusSession, StudyPlan, User

router = APIRouter(prefix="/focus", tags=["focus"])

MAX_MINUTES = 240


class SessionCreate(BaseModel):
    minutes: int = Field(ge=1, le=MAX_MINUTES)
    label: str = Field(default="Focus session", max_length=200)
    plan_id: str | None = None
    task_id: str | None = None


def _out(s: FocusSession) -> dict:
    return {"id": s.id, "minutes": s.minutes, "label": s.label,
            "plan_id": s.plan_id, "task_id": s.task_id, "started_at": s.started_at}


@router.post("", status_code=status.HTTP_201_CREATED)
async def log_session(req: SessionCreate, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    """Log a completed focus session."""
    if req.plan_id:
        plan = await session.get(StudyPlan, req.plan_id)
        if plan is None or plan.user_id != user.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found")
    fs = FocusSession(user_id=user.id, minutes=req.minutes, label=req.label,
                      plan_id=req.plan_id, task_id=req.task_id)
    session.add(fs)
    await session.commit()
    await session.refresh(fs)
    return _out(fs)


@router.get("/history")
async def history(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(
        select(FocusSession).where(FocusSession.user_id == user.id)
        .order_by(FocusSession.started_at.desc()).limit(100))).scalars().all()
    return [_out(s) for s in rows]


@router.get("/stats")
async def stats(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    now = datetime.now(timezone.utc)
    today = now.date()
    week_ago = now - timedelta(days=7)
    month_ago = now - timedelta(days=30)

    week = (await session.execute(
        select(func.count(FocusSession.id), func.coalesce(func.sum(FocusSession.minutes), 0))
        .where(FocusSession.user_id == user.id, FocusSession.started_at >= week_ago))).one()
    month = (await session.execute(
        select(func.count(FocusSession.id), func.coalesce(func.sum(FocusSession.minutes), 0))
        .where(FocusSession.user_id == user.id, FocusSession.started_at >= month_ago))).one()

    today_start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
    today_min = (await session.execute(
        select(func.coalesce(func.sum(FocusSession.minutes), 0))
        .where(FocusSession.user_id == user.id, FocusSession.started_at >= today_start))).scalar_one()

    # Per-day totals for the last 28 days (for the activity chart)
    since = now - timedelta(days=28)
    day = cast(func.timezone("UTC", FocusSession.started_at), Date)
    per_day = dict((await session.execute(
        select(day, func.sum(FocusSession.minutes))
        .where(FocusSession.user_id == user.id, FocusSession.started_at >= since)
        .group_by(day))).all())

    return {
        "today_minutes": int(today_min),
        "week": {"sessions": week[0], "minutes": int(week[1])},
        "month": {"sessions": month[0], "minutes": int(month[1])},
        "per_day": {(today - timedelta(days=i)).isoformat(): int(per_day.get(today - timedelta(days=i), 0))
                    for i in range(27, -1, -1)},
    }
