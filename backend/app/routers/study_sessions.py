from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import studytime
from app.auth import get_current_user
from app.coach import streak
from app.db import get_session
from app.models import StudySession, User
from app.routers.progress import activity_days, study_days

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


HEATMAP_DAYS = 84


async def seconds_by_day(session: AsyncSession, user_id: str) -> dict:
    """Seconds studied on each of the student's days that has any."""
    day = studytime.day_of(StudySession.started_at)
    rows = await session.execute(select(day, func.sum(StudySession.duration_seconds))
                                 .where(StudySession.user_id == user_id).group_by(day))
    return {d: int(n) for d, n in rows.all()}


@router.get("/stats")
async def stats(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    today = studytime.today()
    week_start = studytime.day_start(today - timedelta(days=6))

    by_day = await seconds_by_day(session, user.id)

    def minutes(days_ago: int) -> float:
        return round(by_day.get(today - timedelta(days=days_ago), 0) / 60, 1)

    # By activity this week
    by_activity_rows = (await session.execute(
        select(StudySession.activity_type, func.sum(StudySession.duration_seconds))
        .where(StudySession.user_id == user.id, StudySession.started_at >= week_start)
        .group_by(StudySession.activity_type)
    )).all()
    by_activity = {row[0]: round(int(row[1]) / 60, 1) for row in by_activity_rows}

    days = [{"date": (today - timedelta(days=i)).isoformat(), "minutes": minutes(i)} for i in range(HEATMAP_DAYS - 1, -1, -1)]
    return {
        "today_minutes": minutes(0),
        "week_minutes": round(sum(by_day.get(today - timedelta(days=i), 0) for i in range(7)) / 60, 1),
        "streak_days": streak(study_days(await activity_days(session, user.id, today)), today),
        "by_activity": by_activity,
        "daily_breakdown": days[-7:],
        "heatmap": days,  # 12 weeks, oldest first
    }
