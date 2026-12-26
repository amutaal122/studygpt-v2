"""What to do today, in one call: flashcards due, today's study-plan tasks and focus minutes. Days follow app/studytime.py."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import studytime
from app.auth import get_current_user
from app.db import get_session
from app.models import Card, FocusSession, StudyPlan, User

router = APIRouter(prefix="/today", tags=["today"])

MAX_PLANS = 3


@router.get("")
async def today(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    now = datetime.now(timezone.utc)
    day = studytime.today()
    day_start = studytime.day_start(day)

    due = (await session.execute(select(func.count(Card.id)).where(
        Card.user_id == user.id, Card.due_at <= now))).scalar_one()
    focus = (await session.execute(select(func.coalesce(func.sum(FocusSession.minutes), 0)).where(
        FocusSession.user_id == user.id, FocusSession.started_at >= day_start))).scalar_one()

    plans = (await session.execute(select(StudyPlan).where(StudyPlan.user_id == user.id, StudyPlan.exam_date > day)
                                   .order_by(StudyPlan.exam_date).limit(MAX_PLANS))).scalars().all()
    tasks = []
    for p in plans:
        entry = next((d for d in p.days if d["date"] == day.isoformat()), None)
        for t in entry["tasks"] if entry else []:
            tasks.append({"plan_id": p.id, "plan_title": p.title, "days_left": (p.exam_date - day).days,
                          "task_id": t["id"], "kind": t["kind"], "text": t["text"], "done": t["done"]})

    return {"date": day.isoformat(), "cards_due": due, "focus_minutes": int(focus), "tasks": tasks}
