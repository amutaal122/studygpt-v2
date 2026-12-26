"""The sign-in cookies. Scripts in the page cannot read them (HttpOnly), so a script injection cannot steal a session.

Because the browser sends cookies by itself, a change made with a cookie must also come from one of our own pages.
"""

from fastapi import HTTPException, Request, Response, status

from app.config import Settings

ACCESS = "sg_access"
REFRESH = "sg_refresh"
REFRESH_DAYS = 30
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def require_own_origin(request: Request, settings: Settings) -> None:
    """Refuse a change that another site's page sent (SameSite stops most; this stops the rest)."""
    if request.method not in SAFE_METHODS and request.headers.get("origin") not in settings.cors_origins:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This request did not come from the StudyGPT app.")


def set_session(response: Response, tokens: dict, settings: Settings) -> None:
    for name, value, age in ((ACCESS, tokens["access_token"], int(tokens.get("expires_in") or 3600)),
                             (REFRESH, tokens["refresh_token"], REFRESH_DAYS * 86400)):
        response.set_cookie(name, value, max_age=age, path="/", httponly=True, samesite="lax",
                            secure=settings.cookie_secure)


def clear_session(response: Response, settings: Settings) -> None:
    for name in (ACCESS, REFRESH):
        response.delete_cookie(name, path="/", httponly=True, samesite="lax", secure=settings.cookie_secure)
