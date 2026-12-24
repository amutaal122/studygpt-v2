from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.entitlements import requests_today, tokens_used_this_month
from app.models import User
from app.schemas import UsageOut

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/usage", response_model=UsageOut)
async def usage(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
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
    )
