"""Sign in with a 6-digit emailed code or the emailed link. Supabase sends and checks both; the tokens stay in HttpOnly
cookies. The link uses PKCE: it only works in the browser that asked for it, so nobody can sign a student into another
account with a link of their own."""

import base64
import hashlib
import logging
import secrets
from typing import Annotated
from urllib.parse import quote

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints

from app.auth import decode_token
from app.config import Settings, get_settings
from app.cookies import ACCESS, REFRESH, clear_session, require_own_origin, set_session
from app.ratelimit import client_ip, get_limiter, limit_ip

log = logging.getLogger("studygpt.auth")
router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL = r"^[^\s@]+@[^\s@]+\.[^\s@]+$"
# Per 10 minutes. Counted per address AND network, so a stranger cannot lock a student out from elsewhere; the wider
# per-address cap still stops guessing spread over many networks. The per-network limits are high on purpose: a whole
# campus can share one address.
VERIFIER = "sg_verifier"  # the secret half of an emailed link, kept by the browser that asked for it
SENDS_PER_EMAIL = 5
TRIES_PER_EMAIL = 8   # a 6-digit code must not be guessable
OVERALL = 4           # times the above, over all networks together
SENDS_PER_IP = 300
TRIES_PER_IP = 600
WINDOW_S = 600


class EmailIn(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254, pattern=EMAIL)]


class CodeIn(EmailIn):
    code: str = Field(pattern=r"^\d{6}$")


class LinkIn(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9-]{8,128}$")


def get_auth_transport() -> httpx.AsyncBaseTransport | None:
    return None  # tests replace this so nothing is sent


async def _supabase(settings: Settings, transport, path: str, body: dict | None = None,
                    bearer: str | None = None) -> httpx.Response:
    if not settings.supabase_url or not settings.supabase_key:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Sign-in is not set up on this server.")
    headers = {"apikey": settings.supabase_key}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    try:
        async with httpx.AsyncClient(transport=transport, timeout=20) as client:
            return await client.post(f"{settings.supabase_url.rstrip('/')}/auth/v1{path}", json=body or {}, headers=headers)
    except httpx.HTTPError as e:
        log.warning("sign-in service unreachable: %s", type(e).__name__)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Cannot reach the sign-in service. Please try again.")


def _guard(request: Request, settings: Settings = Depends(get_settings)) -> None:
    require_own_origin(request, settings)


async def _limit(limiter, request: Request, what: str, email: str, n: int) -> None:
    key = hashlib.sha256(email.encode()).hexdigest()[:32]  # the address itself is not stored
    if not (await limiter.hit(f"{what}:{key}:{client_ip(request)}", n, WINDOW_S)
            and await limiter.hit(f"{what}:{key}", n * OVERALL, WINDOW_S)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Please wait 10 minutes and try again.")


@router.post("/otp/request", status_code=status.HTTP_204_NO_CONTENT,
             dependencies=[Depends(_guard), Depends(limit_ip("otp", SENDS_PER_IP, WINDOW_S))])
async def send_code(req: EmailIn, request: Request, response: Response, settings: Settings = Depends(get_settings), limiter=Depends(get_limiter),
                    transport=Depends(get_auth_transport)):
    email = req.email
    await _limit(limiter, request, "otp", email, SENDS_PER_EMAIL)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    back = quote(f"{request.headers['origin']}/login", safe="")  # one of our own pages: _guard checked it
    r = await _supabase(settings, transport, f"/otp?redirect_to={back}",
                        {"email": email, "create_user": True, "code_challenge": challenge, "code_challenge_method": "s256"})
    if r.status_code == 429:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "A code was sent recently. Please wait a minute and try again.")
    if r.status_code >= 400:
        log.warning("sign-in code not sent: HTTP %s", r.status_code)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "We could not send the email. Please try again later.")  # not 502: tunnels and CDNs swap its message for their own page
    response.set_cookie(VERIFIER, verifier, max_age=3600, path="/", httponly=True, samesite="lax", secure=settings.cookie_secure)


@router.post("/link/verify", dependencies=[Depends(_guard), Depends(limit_ip("verify", TRIES_PER_IP, WINDOW_S))])
async def verify_link(req: LinkIn, request: Request, response: Response, settings: Settings = Depends(get_settings),
                      transport=Depends(get_auth_transport)):
    verifier = request.cookies.get(VERIFIER)
    if not verifier:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Open the link in the browser where you asked for it, or request a new one.")
    r = await _supabase(settings, transport, "/token?grant_type=pkce", {"auth_code": req.code, "code_verifier": verifier})
    if r.status_code in (401, 429) or r.status_code >= 500:
        log.warning("sign-in link not checked: HTTP %s", r.status_code)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Cannot reach the sign-in service. Please try again.")
    if r.status_code >= 400:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That link has expired or was already used. Request a new one.")
    tokens = r.json()
    set_session(response, tokens, settings)
    response.delete_cookie(VERIFIER, path="/", httponly=True, samesite="lax", secure=settings.cookie_secure)
    return {"user": {"id": tokens["user"]["id"], "email": tokens["user"].get("email")}}


@router.post("/otp/verify", dependencies=[Depends(_guard), Depends(limit_ip("verify", TRIES_PER_IP, WINDOW_S))])
async def verify_code(req: CodeIn, request: Request, response: Response, settings: Settings = Depends(get_settings),
                      limiter=Depends(get_limiter), transport=Depends(get_auth_transport)):
    email = req.email
    await _limit(limiter, request, "verify", email, TRIES_PER_EMAIL)
    r = await _supabase(settings, transport, "/verify", {"type": "email", "email": email, "token": req.code})
    if r.status_code == 429:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "The sign-in service is busy. Wait a minute, then use the same code.")
    if r.status_code == 401 or r.status_code >= 500:  # 401: this server's key is wrong, not the student's code
        log.warning("sign-in code not checked: HTTP %s", r.status_code)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Cannot reach the sign-in service. Please try again.")
    if r.status_code >= 400:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That code is wrong or has expired. Check it or request a new one.")
    tokens = r.json()
    set_session(response, tokens, settings)
    return {"user": {"id": tokens["user"]["id"], "email": tokens["user"].get("email")}}


async def _user_from(token: str | None, settings: Settings) -> dict | None:
    if not token:
        return None
    try:
        claims = await decode_token(token, settings)
    except jwt.PyJWTError:
        return None
    return {"id": claims["sub"], "email": claims.get("email")}


async def _refresh(refresh: str, settings: Settings, transport) -> dict | None:
    """New tokens, or None when the session has really ended. A service fault raises, so nobody is signed out by it."""
    r = await _supabase(settings, transport, "/token?grant_type=refresh_token", {"refresh_token": refresh})
    if r.status_code in (400, 401, 403):
        return None
    if r.status_code >= 400:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Cannot reach the sign-in service. Please try again.")
    return r.json()


@router.get("/session")
async def current_session(request: Request, response: Response, settings: Settings = Depends(get_settings),
                          transport=Depends(get_auth_transport)):
    """Who is signed in, or {"user": null}. Never a 401, so the page cannot bounce between redirects."""
    response.headers["Cache-Control"] = "no-store"
    if user := await _user_from(request.cookies.get(ACCESS), settings):
        return {"user": user}
    refresh = request.cookies.get(REFRESH)
    if not refresh:
        return {"user": None}
    tokens = await _refresh(refresh, settings, transport)
    if tokens is None:
        clear_session(response, settings)
        return {"user": None}
    set_session(response, tokens, settings)
    return {"user": {"id": tokens["user"]["id"], "email": tokens["user"].get("email")}}


@router.post("/refresh", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(_guard)])
async def refresh_session(request: Request, settings: Settings = Depends(get_settings),
                          transport=Depends(get_auth_transport)):
    refresh = request.cookies.get(REFRESH)
    tokens = await _refresh(refresh, settings, transport) if refresh else None
    if tokens is None:
        out = JSONResponse({"detail": "Please sign in again."}, status_code=status.HTTP_401_UNAUTHORIZED)
        clear_session(out, settings)
        return out
    out = Response(status_code=status.HTTP_204_NO_CONTENT)
    set_session(out, tokens, settings)
    return out


async def _end_session(request: Request, settings: Settings, transport) -> None:
    """Revoke the session at Supabase. An access token lasts an hour, so it is renewed first when it has lapsed:
    otherwise the long-lived refresh token would stay usable after signing out."""
    async def revoke(token: str) -> bool:
        return (await _supabase(settings, transport, "/logout?scope=local", bearer=token)).status_code < 400

    if (token := request.cookies.get(ACCESS)) and await revoke(token):
        return
    refresh = request.cookies.get(REFRESH)
    if refresh and (tokens := await _refresh(refresh, settings, transport)):
        if not await revoke(tokens["access_token"]):
            log.warning("sign-out: the sign-in service refused to end the session")


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(_guard)])
async def logout(request: Request, settings: Settings = Depends(get_settings), transport=Depends(get_auth_transport)):
    try:
        await _end_session(request, settings, transport)
    except HTTPException:
        log.warning("sign-out: the session could not be ended at the sign-in service")
    out = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session(out, settings)
    return out
