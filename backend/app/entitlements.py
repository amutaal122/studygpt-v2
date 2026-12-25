"""Entitlement checks: every costly action goes through here.

402 = plan does not include the feature / limit (upgrade needed)
429 = quota exhausted for the period (wait or upgrade)
"""

from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.llm.byo import BYO_PREFIX, has_usable_key
from app.models import Document, UsageLedger, User
from app.ratelimit import check_user, get_limiter


def _upgrade(detail: str, code: int = status.HTTP_402_PAYMENT_REQUIRED) -> HTTPException:
    return HTTPException(code, {"message": detail, "upgrade": True})


def _month_start() -> datetime:
    now = datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _day_start() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def _shared_pool():
    """Usage that ran on the student's own key does not count toward the plan's caps."""
    return UsageLedger.model.not_like(BYO_PREFIX + "%")


async def tokens_used_this_month(session: AsyncSession, user_id: str) -> int:
    q = select(func.coalesce(func.sum(UsageLedger.tokens_in + UsageLedger.tokens_out), 0)).where(
        UsageLedger.user_id == user_id, UsageLedger.created_at >= _month_start(), _shared_pool()
    )
    return int((await session.execute(q)).scalar_one())


async def requests_today(session: AsyncSession, user_id: str) -> int:
    # Follow-up suggestions, answer checks and study-only checks are side calls the student did not ask for: they use tokens but do not eat the daily request cap.
    q = select(func.count(UsageLedger.id)).where(
        UsageLedger.user_id == user_id, UsageLedger.created_at >= _day_start(), UsageLedger.feature.not_in(("suggest", "verify", "gate")),
        _shared_pool(),
    )
    return int((await session.execute(q)).scalar_one())


async def ensure_quota(session: AsyncSession, user: User) -> None:
    """Raise 429 if the monthly token cap or the daily request cap is used up."""
    if await tokens_used_this_month(session, user.id) >= user.plan.monthly_token_cap:
        raise _upgrade("Monthly token limit reached", status.HTTP_429_TOO_MANY_REQUESTS)
    if await requests_today(session, user.id) >= user.plan.daily_request_cap:
        raise _upgrade("Daily request limit reached", status.HTTP_429_TOO_MANY_REQUESTS)


def ensure_feature(user: User, feature: str) -> None:
    if feature not in user.plan.features:
        raise _upgrade(f"'{feature}' is not included in the {user.plan.name} plan")


def require_feature(feature: str):
    """Dependency: plan includes the feature, monthly token cap and daily request cap not exceeded."""

    async def _dep(
        user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session),
        settings: Settings = Depends(get_settings), limiter=Depends(get_limiter),
    ) -> User:
        ensure_feature(user, feature)
        await check_user(limiter, "ai", user.id, settings.ai_requests_per_minute)  # burst limit, own key or not
        if not await has_usable_key(session, user.id, settings):  # own key: requests run on the student's quota
            await ensure_quota(session, user)
        return user

    return _dep


async def check_upload_allowed(session: AsyncSession, user: User, size_bytes: int) -> None:
    if size_bytes > user.plan.max_file_mb * 1024 * 1024:
        raise _upgrade(f"File exceeds the {user.plan.max_file_mb} MB limit of the {user.plan.name} plan")
    count = (
        await session.execute(select(func.count(Document.id)).where(Document.user_id == user.id))
    ).scalar_one()
    if count >= user.plan.max_documents:
        raise _upgrade(f"Document limit ({user.plan.max_documents}) reached on the {user.plan.name} plan")


async def record_usage(
    session: AsyncSession, user_id: str, feature: str, model: str,
    tokens_in: int, tokens_out: int, cost_usd: float = 0.0,
) -> None:
    session.add(UsageLedger(user_id=user_id, feature=feature, model=model,
                            tokens_in=tokens_in, tokens_out=tokens_out, cost_usd=cost_usd))
    await session.commit()
