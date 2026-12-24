"""Simple fixed-window rate limits in Redis, per client IP or per user.

Fails open: if Redis is unreachable the request is allowed (and a warning logged), so a Redis outage never takes
the app down. Behind a reverse proxy, client IPs come from the proxy; set the proxy to pass the real address
(e.g. uvicorn --proxy-headers --forwarded-allow-ips) or every visitor shares one limit.
"""

import logging
import time

from fastapi import Depends, HTTPException, Request, status

from app.config import Settings, get_settings

log = logging.getLogger("studygpt.ratelimit")


class RedisLimiter:
    def __init__(self, url: str):
        import redis.asyncio as redis
        self._r = redis.from_url(url, socket_connect_timeout=0.5, socket_timeout=0.5)

    async def hit(self, key: str, limit: int, window_s: int) -> bool:
        """Count one request; True if it is within the limit."""
        bucket = f"rl:{key}:{int(time.time() // window_s)}"
        try:
            async with self._r.pipeline(transaction=True) as p:
                n, _ = await p.incr(bucket).expire(bucket, window_s + 1).execute()
            return int(n) <= limit
        except Exception as e:  # noqa: BLE001  fail open
            log.warning("rate limit check skipped (Redis unavailable): %s", type(e).__name__)
            return True


class NoLimiter:
    async def hit(self, key: str, limit: int, window_s: int) -> bool:
        return True


_limiter: RedisLimiter | None = None


def get_limiter(settings: Settings = Depends(get_settings)):
    """Process-wide limiter. Overridable in tests."""
    global _limiter
    if not settings.rate_limit_enabled:
        return NoLimiter()
    if _limiter is None:
        _limiter = RedisLimiter(settings.redis_url)
    return _limiter


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def limit_ip(name: str, limit: int | str, window_s: int = 60):
    """Dependency: at most `limit` requests per `window_s` seconds from one client IP.
    `limit` may name a Settings field (e.g. "public_views_per_minute") so it is configurable."""
    async def _dep(request: Request, limiter=Depends(get_limiter), settings: Settings = Depends(get_settings)) -> None:
        n = getattr(settings, limit) if isinstance(limit, str) else limit
        if not await limiter.hit(f"{name}:ip:{client_ip(request)}", n, window_s):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Please wait a minute and try again.")
    return _dep


async def check_user(limiter, name: str, user_id: str, limit: int, window_s: int = 60) -> None:
    if not await limiter.hit(f"{name}:user:{user_id}", limit, window_s):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "You are going too fast. Please wait a minute and try again.")
