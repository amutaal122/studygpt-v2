"""Coach page data: today's goal, one next action, the next exam and the flashcard forecast. Days are UTC."""

from datetime import datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.coach import Facts, next_action, streak, weak_topics
from app.db import get_session
from app.models import Card, Document, StudyPlan, User
from app.routers.quizzes import weak_topics as topic_scores
from app.routers.study_sessions import seconds_by_day

router = APIRouter(prefix="/coach", tags=["coach"])
FORECAST_DAYS = 7
MAX_PLANS = 20


class GoalIn(BaseModel):
    minutes: int = Field(ge=5, le=600)


@router.put("/goal")
async def set_goal(body: GoalIn, user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    user.daily_goal_minutes = body.minutes
    await session.commit()
    return {"minutes": user.daily_goal_minutes}


@router.get("")
async def coach(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    now = datetime.now(timezone.utc)
    today = now.date()
    seconds = await seconds_by_day(session, user.id)
    goal = user.daily_goal_minutes
    met = seconds.get(today, 0) >= goal * 60  # whole seconds, the same test the streak uses
    today_min = round(seconds.get(today, 0) / 60, 1)

    due_day = cast(func.timezone("UTC", Card.due_at), Date)
    end = datetime.combine(today + timedelta(days=FORECAST_DAYS), time(), timezone.utc)
    per_day = dict((await session.execute(
        select(due_day, func.count(Card.id)).where(Card.user_id == user.id, Card.due_at < end).group_by(due_day))).all())
    forecast = [{"date": (today + timedelta(days=i)).isoformat(), "cards": per_day.get(today + timedelta(days=i), 0)}
                for i in range(FORECAST_DAYS)]
    forecast[0]["cards"] = sum(n for d, n in per_day.items() if d <= today)  # overdue cards wait for you today
    due_now = (await session.execute(select(func.count(Card.id)).where(
        Card.user_id == user.id, Card.due_at <= now))).scalar_one()

    plans = (await session.execute(select(StudyPlan).where(StudyPlan.user_id == user.id, StudyPlan.exam_date >= today)
                                   .order_by(StudyPlan.exam_date).limit(MAX_PLANS))).scalars().all()
    open_ = [(p, t["text"]) for p in plans for d in p.days if d["date"] == today.isoformat()
             for t in d["tasks"] if not t["done"]]
    tasks = tuple((p.id, text) for p, text in open_)
    task_exam_days = (open_[0][0].exam_date - today).days if open_ else None
    exam = {"plan_id": plans[0].id, "title": plans[0].title, "days_left": (plans[0].exam_date - today).days} if plans else None

    has_docs = (await session.execute(select(Document.id).where(Document.user_id == user.id).limit(1))).first() is not None
    has_cards = (await session.execute(select(Card.id).where(Card.user_id == user.id).limit(1))).first() is not None
    weak = weak_topics(await topic_scores(user=user, session=session))
    action = next_action(Facts(cards_due=due_now, open_tasks=tasks, exam_days=task_exam_days, goal_met=met,
                               weak_topics=weak, goal_minutes=goal, today_minutes=today_min,
                               has_material=has_docs or has_cards))
    return {
        "goal": {"minutes": goal, "today_minutes": today_min, "met": met,
                 "streak_days": streak({d for d, s in seconds.items() if s >= goal * 60}, today)},
        "action": action, "exam": exam, "forecast": forecast,
        "weak_topics": [{"topic": t, "accuracy": a} for t, a in weak[:3]],
    }
