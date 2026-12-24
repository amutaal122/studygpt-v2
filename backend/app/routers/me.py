from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.entitlements import requests_today, tokens_used_this_month
from app.levels import Level
from app.llm.byo import list_keys
from app.models import User
from app.schemas import UsageOut

router = APIRouter(prefix="/me", tags=["me"])


class PreferencesIn(BaseModel):
    level: Level | None = None  # null clears the default


@router.get("/preferences")
async def get_preferences(user: User = Depends(get_current_user)):
    return {"level": user.level}


@router.put("/preferences")
async def set_preferences(body: PreferencesIn, user: User = Depends(get_current_user),
                          session: AsyncSession = Depends(get_session)):
    """Save the default study level used when a request does not name one."""
    user.level = body.level
    await session.commit()
    return {"level": user.level}


@router.get("/usage", response_model=UsageOut)
async def usage(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session),
                settings: Settings = Depends(get_settings)):
    p = user.plan
    return UsageOut(
        plan=p.code,
        tokens_used=await tokens_used_this_month(session, user.id),
        tokens_cap=p.monthly_token_cap,
        requests_today=await requests_today(session, user.id),
        requests_cap=p.daily_request_cap,
        max_file_mb=p.max_file_mb,
        max_documents=p.max_documents,
        features=list(p.features),
        own_keys=[k.provider for k in await list_keys(session, user.id, settings) if k.usable],
    )
