import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.account import delete_data, export_data
from app.auth import get_current_user, require_student
from app.config import Settings, get_settings
from app.db import get_session
from app.entitlements import requests_today, tokens_used_this_month
from app.levels import Level
from app.llm.byo import list_keys
from app.models import Document, User
from app.schemas import UsageOut

router = APIRouter(prefix="/me", tags=["me"])


class PreferencesIn(BaseModel):
    level: Level | None = None  # null clears the default


@router.get("/access")
async def my_access(user: User = Depends(get_current_user), settings: Settings = Depends(get_settings)):
    """Open to every signed-in account, like export and delete-data below: a blocked student still needs all three."""
    return {"students_only": settings.students_only, "is_student": user.is_student,
            "allowed": user.is_student or not settings.students_only}


@router.get("/preferences")
async def get_preferences(user: User = Depends(require_student)):
    return {"level": user.level}


@router.put("/preferences")
async def set_preferences(body: PreferencesIn, user: User = Depends(require_student),
                          session: AsyncSession = Depends(get_session)):
    """Save the default study level used when a request does not name one."""
    user.level = body.level
    await session.commit()
    return {"level": user.level}


@router.get("/usage", response_model=UsageOut)
async def usage(user: User = Depends(require_student), session: AsyncSession = Depends(get_session),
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


@router.get("/export")
async def export_my_data(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """Everything the student made, as one JSON file (uploaded files and their own API keys are not included)."""
    data = await export_data(session, user)
    return Response(json.dumps(data, ensure_ascii=False, indent=2), media_type="application/json",
                    headers={"Content-Disposition": 'attachment; filename="studygpt-data.json"', "Cache-Control": "no-store"})


@router.get("/files/{document_id}")
async def download_my_file(document_id: str, user: User = Depends(get_current_user),
                           session: AsyncSession = Depends(get_session)):
    """An uploaded original, for its owner only. Open to blocked accounts too: it is their file."""
    doc = await session.get(Document, document_id)
    if doc is None or doc.user_id != user.id or not doc.storage_path or not Path(doc.storage_path).is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    return FileResponse(doc.storage_path, filename=doc.filename, media_type="application/octet-stream",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


class DeleteDataIn(BaseModel):
    confirm: str  # must be "DELETE"


@router.post("/delete-data")
async def delete_my_data(body: DeleteDataIn, user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session)):
    """Permanently delete documents, chats, notes, summaries, quizzes, flashcards, plans and own keys.
    The account, plan and usage meter stay."""
    if body.confirm != "DELETE":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, 'Send {"confirm": "DELETE"} to confirm.')
    return {"deleted": await delete_data(session, user)}
