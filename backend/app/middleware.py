"""HTTP middleware, written as plain ASGI so chat streams (server-sent events) are never buffered.

Order, outermost first: CORS -> RequestContext -> BodyLimit -> RateLimit -> the app.
  * RequestContext: a request id on every response, security headers, timing and one access-log line.
  * BodyLimit: refuses oversized or chunked request bodies before the app reads them.
  * RateLimit: per-token, per-address, write and upload limits with Retry-After and X-RateLimit-* headers.
"""

import hashlib
import logging
import re
import time
import uuid
from collections.abc import Callable

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import cookie_parser
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings, get_settings
from app.cookies import ACCESS
from app.ratelimit import make_limiter

log = logging.getLogger("studygpt.http")

REQUEST_ID_HEADER = "X-Request-ID"
_ID_OK = re.compile(r"^[A-Za-z0-9._-]{1,64}$")  # a caller-supplied id must be plain: it ends up in logs and headers
BODY_METHODS = {"POST", "PUT", "PATCH"}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
EXEMPT_PATHS = {"/health"}
UPLOAD_PATH = "/documents"


def request_id_of(scope: Scope) -> str | None:
    return (scope.get("state") or {}).get("request_id")


def _mask(path: str) -> str:
    """Public share links carry a secret in the path: never log it."""
    return re.sub(r"^(/public/|/flashcards/shared/)[^/]+", r"\1*", path)


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        rid = headers.get(REQUEST_ID_HEADER, "")
        rid = rid if _ID_OK.match(rid) else uuid.uuid4().hex
        scope.setdefault("state", {})["request_id"] = rid
        has_auth = _credential(headers) is not None
        started = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                h = MutableHeaders(scope=message)
                h[REQUEST_ID_HEADER] = rid
                h.setdefault("X-Content-Type-Options", "nosniff")
                h.setdefault("X-Frame-Options", "DENY")
                h.setdefault("Referrer-Policy", "no-referrer")
                if has_auth:
                    h.setdefault("Cache-Control", "no-store")  # a signed-in student's data is never kept by a shared cache
                h["Server-Timing"] = f"app;dur={(time.perf_counter() - started) * 1000:.0f}"
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            ms = (time.perf_counter() - started) * 1000
            log.log(logging.WARNING if status >= 500 else logging.INFO, "%s %s -> %s in %.0f ms [%s]",
                    scope["method"], _mask(scope["path"]), status, ms, rid)


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, settings: Callable[[], Settings] = get_settings):
        self.app = app
        self._settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in BODY_METHODS:
            return await self.app(scope, receive, send)
        s = self._settings()
        headers = Headers(scope=scope)
        problem: tuple[int, str] | None = None
        if "chunked" in headers.get("transfer-encoding", "").lower():
            problem = (411, "Send the request with a Content-Length.")  # we cannot cap a body of unknown size
        elif (cl := headers.get("content-length")) is not None:
            try:
                size = int(cl)
                if size < 0:
                    raise ValueError
            except ValueError:
                problem = (400, "Invalid Content-Length.")
            else:
                upload = scope["method"] == "POST" and scope["path"].rstrip("/") == UPLOAD_PATH
                limit = s.max_upload_body_bytes if upload else s.max_body_bytes
                if size > limit:
                    mb = limit / 1_000_000
                    problem = (413, f"That is too large to send (the limit is {mb:.0f} MB).")
        if problem:
            return await JSONResponse({"detail": problem[1]}, status_code=problem[0])(scope, receive, send)
        await self.app(scope, receive, send)


def _client_ip(scope: Scope) -> str:
    client = scope.get("client")
    return client[0] if client else "unknown"


def _credential(headers: Headers) -> str | None:
    """What the request signs in with: the bearer header, or the sign-in cookie."""
    if auth := headers.get("authorization"):
        return auth
    return cookie_parser(headers.get("cookie", "")).get(ACCESS) or None


def _token_key(auth: str) -> str:
    """A stable id for one signed-in session that is not the token itself (the token is never stored)."""
    return hashlib.sha256(auth.encode()).hexdigest()[:32]


class RateLimitMiddleware:
    def __init__(self, app: ASGIApp, settings: Callable[[], Settings] = get_settings, limiter=None):
        self.app = app
        self._settings = settings
        self._limiter = limiter  # tests pass an in-memory one; otherwise built from the settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] == "OPTIONS" or scope["path"] in EXEMPT_PATHS:
            return await self.app(scope, receive, send)
        s = self._settings()
        limiter = self._limiter or make_limiter(s)
        ip = _client_ip(scope)
        auth = _credential(Headers(scope=scope))
        method, path = scope["method"], scope["path"].rstrip("/")
        checks = [("ip", f"api:ip:{ip}", s.api_requests_per_minute_ip)]
        if auth:
            who = _token_key(auth)
            checks.append(("token", f"api:tok:{who}", s.api_requests_per_minute_token))
            if method in WRITE_METHODS:
                checks.append(("write", f"write:tok:{who}", s.write_requests_per_minute))
            if method == "POST" and path == UPLOAD_PATH:
                checks.append(("upload", f"upload:tok:{who}", s.uploads_per_minute))
        else:
            checks.append(("anonymous", f"anon:ip:{ip}", s.anonymous_requests_per_minute))

        tightest: tuple[int, int, int] | None = None  # (remaining, limit, seconds to reset)
        for name, key, limit in checks:
            try:
                hit = await limiter.hit_info(key, limit, 60)
            except Exception as e:  # noqa: BLE001  a broken limiter must never take the API down
                log.warning("rate limit check skipped: %s", type(e).__name__)
                continue
            if not hit.allowed:
                log.warning("rate limited (%s) %s %s [%s]", name, method, _mask(scope["path"]), request_id_of(scope))
                what = {"upload": "uploading too fast", "write": "making changes too fast"}.get(name, "sending requests too fast")
                resp = JSONResponse({"detail": f"You are {what}. Please wait {hit.retry_after} seconds and try again."},
                                    status_code=429, headers={"Retry-After": str(hit.retry_after),
                                                              "X-RateLimit-Limit": str(limit), "X-RateLimit-Remaining": "0",
                                                              "X-RateLimit-Reset": str(hit.retry_after)})
                return await resp(scope, receive, send)
            remaining = max(0, limit - hit.count)
            if hit.count and (tightest is None or remaining < tightest[0]):
                tightest = (remaining, limit, hit.retry_after)

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start" and tightest:
                h = MutableHeaders(scope=message)
                remaining, limit, reset = tightest
                h["X-RateLimit-Limit"], h["X-RateLimit-Remaining"], h["X-RateLimit-Reset"] = str(limit), str(remaining), str(reset)
            await send(message)

        await self.app(scope, receive, send_wrapper)
