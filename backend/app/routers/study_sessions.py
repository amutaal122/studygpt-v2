from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.models import StudySession, User

router = APIRouter(prefix="/study-sessions", tags=["study-sessions"])

ACTIVITY_TYPES = ("quiz", "flashcards", "notes", "focus")


class SessionCreate(BaseModel):
    activity_type: Literal["quiz", "flashcards", "notes", "focus"]
    started_at: datetime
    duration_seconds: int = Field(ge=1, le=86400)
    metadata_: dict | None = Field(default=None, alias="metadata")


def _out(s: StudySession) -> dict:
    return {
        "id": s.id,
        "activity_type": s.activity_type,
        "started_at": s.started_at,
        "duration_seconds": s.duration_seconds,
        "metadata": s.metadata_,
        "created_at": s.created_at,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def log_session(req: SessionCreate, user: User = Depends(get_current_user),
                      session: AsyncSession = Depends(get_session)):
    ss = StudySession(
        user_id=user.id,
        activity_type=req.activity_type,
        started_at=req.started_at,
        duration_seconds=req.duration_seconds,
        metadata_=req.metadata_,
    )
    session.add(ss)
    await session.commit()
    await session.refresh(ss)
    return _out(ss)


@router.get("/stats")
async def stats(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    now = datetime.now(timezone.utc)
    today = now.date()
    today_start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
    week_start = today_start - timedelta(days=6)

    # Today's minutes
    today_secs = (await session.execute(
        select(func.coalesce(func.sum(StudySession.duration_seconds), 0))
        .where(StudySession.user_id == user.id, StudySession.started_at >= today_start)
    )).scalar_one()

    # This week's minutes
    week_secs = (await session.execute(
        select(func.coalesce(func.sum(StudySession.duration_seconds), 0))
        .where(StudySession.user_id == user.id, StudySession.started_at >= week_start)
    )).scalar_one()

    # Streak: consecutive days with >= 1 session, counting back from today
    day_col = cast(func.timezone("UTC", StudySession.started_at), Date)
    active_days = set(d for (d,) in (await session.execute(
        select(day_col).where(StudySession.user_id == user.id)
        .group_by(day_col)
    )).all())

    streak = 0
    check = today
    while check in active_days:
        streak += 1
        check -= timedelta(days=1)

    # By activity this week
    by_activity_rows = (await session.execute(
        select(StudySession.activity_type, func.sum(StudySession.duration_seconds))
        .where(StudySession.user_id == user.id, StudySession.started_at >= week_start)
        .group_by(StudySession.activity_type)
    )).all()
    by_activity = {row[0]: round(int(row[1]) / 60, 1) for row in by_activity_rows}

    # Daily breakdown last 7 days
    daily_rows = dict((await session.execute(
        select(day_col, func.sum(StudySession.duration_seconds))
        .where(StudySession.user_id == user.id, StudySession.started_at >= week_start)
        .group_by(day_col)
    )).all())
    daily_breakdown = [
        {"date": (today - timedelta(days=i)).isoformat(), "minutes": round(int(daily_rows.get(today - timedelta(days=i), 0)) / 60, 1)}
        for i in range(6, -1, -1)
    ]

    return {
        "today_minutes": round(int(today_secs) / 60, 1),
        "week_minutes": round(int(week_secs) / 60, 1),
        "streak_days": streak,
        "by_activity": by_activity,
        "daily_breakdown": daily_breakdown,
    }
