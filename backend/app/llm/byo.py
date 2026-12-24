"""Bring your own API key: a student's own Groq / Gemini / OpenRouter key, encrypted at rest with Fernet.

While a student has a usable key, their AI requests run only on their key (never on the shared free pool),
skip the plan's token and request caps, and are recorded with a `byo-` model prefix so they never count
toward those caps later. Keys are never returned by the API or logged: only the last 4 characters are shown.
"""

import asyncio
import hashlib
import logging
from dataclasses import dataclass

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.llm.factory import BASE_URLS, PROVIDER_ORDER, make_provider
from app.llm.router import LLMRouter
from app.models import UserApiKey

log = logging.getLogger("studygpt.byo")

BYO_PREFIX = "byo-"  # provider label prefix; usage rows whose model starts with it are excluded from quotas
MAX_CACHED_ROUTERS = 500
# Endpoints that need a valid key and cost nothing (no completion is generated).
VERIFY_URLS = {
    "groq": [BASE_URLS["groq"] + "/models"],
    "gemini": [BASE_URLS["gemini"] + "/models"],
    "openrouter": [BASE_URLS["openrouter"] + "/key", BASE_URLS["openrouter"] + "/auth/key"],
}

_routers: dict[str, tuple[tuple, LLMRouter]] = {}  # user_id -> (fingerprint of stored keys, router)


class ByoDisabled(Exception):
    """The server has no encryption key configured, so own keys cannot be stored or used."""


class InvalidKey(Exception):
    """The provider rejected the key."""


class VerifyUnavailable(Exception):
    """The provider could not be reached to check the key."""


@dataclass
class StoredKey:
    provider: str
    hint: str
    usable: bool  # False when it can no longer be decrypted (the server's encryption key changed)


def _fernet(s: Settings) -> Fernet:
    if not s.key_encryption_key:
        raise ByoDisabled()
    try:
        return Fernet(s.key_encryption_key.encode())
    except ValueError as e:
        raise ByoDisabled() from e


def enabled(s: Settings) -> bool:
    try:
        _fernet(s)
        return True
    except ByoDisabled:
        return False


def encrypt(s: Settings, api_key: str) -> str:
    return _fernet(s).encrypt(api_key.encode()).decode()


def _decrypt(f: Fernet, blob: str) -> str | None:
    try:
        return f.decrypt(blob.encode()).decode()
    except InvalidToken:
        return None


async def verify_key(provider: str, api_key: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Raise InvalidKey if the provider rejects the key, VerifyUnavailable if it cannot be checked now."""
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=10.0), transport=transport) as client:
        for url in VERIFY_URLS[provider]:
            try:
                r = await client.get(url, headers={"Authorization": f"Bearer {api_key}"})
            except httpx.HTTPError as e:
                raise VerifyUnavailable() from e
            if r.status_code in (400, 401, 403):
                raise InvalidKey()
            if r.is_success:
                return
            if r.status_code == 404:  # endpoint moved: try the next one
                continue
            raise VerifyUnavailable()
    raise VerifyUnavailable()


async def list_keys(session: AsyncSession, user_id: str, s: Settings) -> list[StoredKey]:
    rows = (await session.execute(select(UserApiKey).where(UserApiKey.user_id == user_id))).scalars().all()
    f = _fernet(s) if enabled(s) else None
    order = {p: i for i, p in enumerate(PROVIDER_ORDER)}
    return [StoredKey(r.provider, r.hint, f is not None and _decrypt(f, r.key_encrypted) is not None)
            for r in sorted(rows, key=lambda r: order.get(r.provider, 99))]


async def user_router(session: AsyncSession, user_id: str, s: Settings) -> LLMRouter | None:
    """The student's own router, or None when they have no usable key (or own keys are disabled)."""
    if not enabled(s):
        return None
    rows = (await session.execute(select(UserApiKey).where(UserApiKey.user_id == user_id))).scalars().all()
    if not rows:
        _drop(user_id)
        return None
    order = {p: i for i, p in enumerate(PROVIDER_ORDER)}
    rows = sorted(rows, key=lambda r: order.get(r.provider, 99))
    # Cache key: the stored ciphertexts plus the server key that decrypts them (a new server key = rebuild).
    kek = hashlib.sha256(s.key_encryption_key.encode()).hexdigest()
    fp = (kek,) + tuple((r.provider, hashlib.sha256(r.key_encrypted.encode()).hexdigest()) for r in rows)
    cached = _routers.get(user_id)
    if cached and cached[0] == fp:
        return cached[1]
    f = _fernet(s)
    providers = []
    for r in rows:
        key = _decrypt(f, r.key_encrypted)
        if key:
            providers.append(make_provider(r.provider, key, s, name=BYO_PREFIX + r.provider))
    if not providers:
        _drop(user_id)
        return None
    router = LLMRouter(providers, cooldown_s=s.llm_cooldown_s, first_token_timeout_s=s.llm_first_token_timeout_s)
    _drop(user_id)
    _routers[user_id] = (fp, router)
    while len(_routers) > MAX_CACHED_ROUTERS:
        _drop(next(iter(_routers)))
    return router


async def has_usable_key(session: AsyncSession, user_id: str, s: Settings) -> bool:
    return await user_router(session, user_id, s) is not None


def _drop(user_id: str) -> None:
    """Forget a cached router and close its HTTP clients (best effort)."""
    old = _routers.pop(user_id, None)
    if not old:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    for p in old[1].providers:
        if hasattr(p, "aclose"):
            loop.create_task(p.aclose())
