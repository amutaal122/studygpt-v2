import hashlib
import re
from pathlib import Path

import anyio
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.entitlements import check_upload_allowed
from app.models import Document, User
from app.schemas import DocumentOut

router = APIRouter(prefix="/documents", tags=["documents"])


def get_enqueuer(request: Request, settings: Settings = Depends(get_settings)):
    """Dependency so tests can swap the queue. Import lazily: Celery is not needed when ingestion is off."""
    if settings.ingestion_mode == "inline":
        return request.app.state.ingestion.enqueue  # started in app/main.py
    if settings.ingestion_mode != "celery":
        return lambda document_id: None
    from app.tasks import enqueue_ingestion

    return enqueue_ingestion

_CHUNK = 1024 * 1024
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]")


def _clean_filename(name: str) -> str:
    base = Path(name).name  # strip any path components
    return _SAFE_NAME.sub("_", base)[:200] or "upload"


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
    enqueue=Depends(get_enqueuer),
):
    uid = user.id  # read now: a rollback below expires the loaded objects
    filename = _clean_filename(file.filename or "upload")
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in settings.allowed_extensions:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Unsupported file type. Allowed: {', '.join(settings.allowed_extensions)}",
        )

    # Read in chunks and stop as soon as the plan's size limit is exceeded.
    limit = user.plan.max_file_mb * 1024 * 1024
    data = bytearray()
    while chunk := await file.read(_CHUNK):
        data.extend(chunk)
        if len(data) > limit:
            await check_upload_allowed(session, user, len(data))  # raises 402
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    await check_upload_allowed(session, user, len(data))

    digest = hashlib.sha256(data).hexdigest()
    existing = (
        await session.execute(select(Document).where(Document.user_id == user.id, Document.sha256 == digest))
    ).scalar_one_or_none()
    if existing:
        if existing.status == "failed":  # allow retry by re-uploading
            existing.status, existing.error = "pending", None
            await session.commit()
            enqueue(existing.id)
        return existing  # idempotent: same file already uploaded

    doc = Document(user_id=user.id, filename=filename, extension=ext, size_bytes=len(data),
                   sha256=digest, storage_path="")
    session.add(doc)
    try:
        await session.flush()  # assigns id
    except IntegrityError:
        # The same file arrived twice at once and the other request stored it first: this is the idempotent case.
        await session.rollback()
        existing = (await session.execute(
            select(Document).where(Document.user_id == uid, Document.sha256 == digest))).scalar_one_or_none()
        if existing is None:
            raise
        return existing

    dest = Path(settings.upload_dir) / user.id / f"{doc.id}.{ext}"
    await anyio.to_thread.run_sync(lambda: (dest.parent.mkdir(parents=True, exist_ok=True), dest.write_bytes(bytes(data))))
    doc.storage_path = str(dest)
    await session.commit()
    enqueue(doc.id)  # only after commit so the worker can see the row
    return doc


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(document_id: str, user: User = Depends(get_current_user),
                       session: AsyncSession = Depends(get_session)):
    doc = await session.get(Document, document_id)
    if doc is None or doc.user_id != user.id:  # same 404 for missing and foreign docs
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc


@router.get("", response_model=list[DocumentOut])
async def list_documents(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = await session.execute(
        select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc())
    )
    return rows.scalars().all()


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: str, user: User = Depends(get_current_user),
                          session: AsyncSession = Depends(get_session)):
    """Delete a document, its chunks (FK cascade) and the stored file.

    Saved summaries, quizzes and decks made from it are kept: they are the student's own study
    material. Their source links simply stop resolving.
    """
    doc = await session.get(Document, document_id)
    if doc is None or doc.user_id != user.id:  # same 404 for missing and foreign docs
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    path = Path(doc.storage_path) if doc.storage_path else None
    await session.delete(doc)
    await session.commit()
    if path is not None:  # after commit: a failed file removal must not resurrect the row
        await anyio.to_thread.run_sync(lambda: path.unlink(missing_ok=True))


class DocumentPatch(BaseModel):
    subject: str | None = Field(default=None, max_length=200)  # null or blank clears it

    @field_validator("subject")
    @classmethod
    def _tidy(cls, v: str | None) -> str | None:
        v = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", v or "")).strip()
        if len(v) > 40:
            raise ValueError("A subject can be at most 40 characters.")
        return v or None


@router.patch("/{document_id}", response_model=DocumentOut)
async def update_document(document_id: str, body: DocumentPatch, user: User = Depends(get_current_user),
                          session: AsyncSession = Depends(get_session)):
    """Label a document with a subject (or clear it) so it can be found and picked in groups."""
    doc = await session.get(Document, document_id)
    if doc is None or doc.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    doc.subject = body.subject
    await session.commit()
    return doc
