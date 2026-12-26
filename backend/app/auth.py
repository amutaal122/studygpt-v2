from functools import lru_cache

import anyio
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.cookies import ACCESS, require_own_origin
from app.db import get_session
from app.models import User
from app.students import proven_email, sync_student

_bearer = HTTPBearer(auto_error=False)
_ASYMMETRIC = ["ES256", "RS256"]


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)  # keys cached; refetched on an unknown `kid`


async def decode_token(token: str, settings: Settings) -> dict:
    """Verify a Supabase access token. The header's `alg` only selects between two fixed allowlists, never
    the algorithm itself: HS256 is checked against the shared secret, ES256/RS256 only against keys from the
    configured JWKS URL (so a token cannot pick `none` or confuse a public key with an HMAC secret)."""
    header = jwt.get_unverified_header(token)
    alg = header.get("alg")
    options = {"require": ["sub", "exp"]}
    extra = {"issuer": settings.jwt_issuer} if settings.jwt_issuer else {}
    if alg == "HS256":
        return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"], audience=settings.jwt_audience,
                          options=options, **extra)
    if alg in _ASYMMETRIC and settings.jwt_jwks_url:
        client = _jwks_client(settings.jwt_jwks_url)
        key = await anyio.to_thread.run_sync(client.get_signing_key_from_jwt, token)  # blocking HTTP: off the loop
        return jwt.decode(token, key.key, algorithms=_ASYMMETRIC, audience=settings.jwt_audience,
                          options=options, **extra)
    raise jwt.InvalidAlgorithmError("unsupported token algorithm")


def _sync_email(user: User, email: str | None) -> bool:
    if not email or user.email == email:
        return False
    user.email = email
    return True


async def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> User:
    """Verify the JWT (sign-in cookie, or a bearer header for other clients) and auto-provision a free-plan user."""
    token = creds.credentials if creds else request.cookies.get(ACCESS)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    if creds is None:
        require_own_origin(request, settings)
    try:
        claims = await decode_token(token, settings)
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")

    user = await session.get(User, claims["sub"])
    if user is None:
        user = User(id=claims["sub"], email=claims.get("email"), plan_code="free", is_student=False)
        sync_student(user, proven_email(claims), settings)
        session.add(user)
        await session.commit()
        await session.refresh(user)
    elif sync_student(user, proven_email(claims), settings) | _sync_email(user, claims.get("email")):
        await session.commit()
        await session.refresh(user)
    return user


NOT_A_STUDENT = ("StudyGPT is for students only. Sign in with your school or university email address "
                 "(for example name@university.edu.pk).")


async def require_student(user: User = Depends(get_current_user), settings: Settings = Depends(get_settings)) -> User:
    """Applied to every router in app/main.py; the exceptions are listed in tests/integration/test_students_only.py."""
    if settings.students_only and user.is_student is not True:
        raise HTTPException(status.HTTP_403_FORBIDDEN, {"message": NOT_A_STUDENT, "code": "students_only"})
    return user
