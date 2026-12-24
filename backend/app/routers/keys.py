"""Bring your own API key: save, list and remove a student's own provider keys. Keys are never returned."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.llm import byo
from app.models import User, UserApiKey

router = APIRouter(prefix="/me/keys", tags=["keys"])

Provider = Literal["groq", "gemini", "openrouter"]


class KeyIn(BaseModel):
    api_key: str = Field(min_length=10, max_length=300)

    @field_validator("api_key")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v or any(c.isspace() for c in v):
            raise ValueError("The key must not contain spaces.")
        return v


def get_key_verifier():
    """Checks a key with the provider. Overridable in tests (no network)."""
    return byo.verify_key


def _require_enabled(s: Settings) -> None:
    if not byo.enabled(s):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Using your own API key is not enabled on this server.")


@router.get("")
async def list_keys(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session),
                    settings: Settings = Depends(get_settings)):
    keys = await byo.list_keys(session, user.id, settings) if byo.enabled(settings) else []
    return {"enabled": byo.enabled(settings),
            "keys": [{"provider": k.provider, "hint": k.hint, "usable": k.usable} for k in keys]}


@router.put("/{provider}")
async def save_key(provider: Provider, body: KeyIn, user: User = Depends(get_current_user),
                   session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings),
                   verify=Depends(get_key_verifier)):
    """Check the key with the provider, then store it encrypted (replacing any earlier key for that provider)."""
    _require_enabled(settings)
    try:
        await verify(provider, body.api_key)
    except byo.InvalidKey:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{provider.capitalize()} did not accept this key.")
    except byo.VerifyUnavailable:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY,
                            f"Could not reach {provider.capitalize()} to check the key. Please try again.")
    row = (await session.execute(select(UserApiKey).where(UserApiKey.user_id == user.id,
                                                          UserApiKey.provider == provider))).scalar_one_or_none()
    if row is None:
        row = UserApiKey(user_id=user.id, provider=provider)
        session.add(row)
    row.key_encrypted = byo.encrypt(settings, body.api_key)
    row.hint = body.api_key[-4:]
    await session.commit()
    return {"provider": provider, "hint": row.hint, "usable": True}


@router.delete("/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_key(provider: Provider, user: User = Depends(get_current_user),
                     session: AsyncSession = Depends(get_session)):
    await session.execute(delete(UserApiKey).where(UserApiKey.user_id == user.id, UserApiKey.provider == provider))
    await session.commit()
