import asyncio

import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import DataError, IntegrityError

from app.config import Settings
from app.main import _bad_data, _conflict, _unexpected
from app.middleware import BodyLimitMiddleware, RateLimitMiddleware, RequestContextMiddleware
from app.ratelimit import MemoryLimiter

AUTH = {"Authorization": "Bearer tok-alice"}
OTHER = {"Authorization": "Bearer tok-bob"}


def make_app(**kw):
    settings = Settings(jwt_secret="x" * 32, **{"api_requests_per_minute_token": 5, "api_requests_per_minute_ip": 50,
                                                "anonymous_requests_per_minute": 3, "write_requests_per_minute": 2,
                                                "uploads_per_minute": 1, "max_body_bytes": 100, "max_upload_body_bytes": 1000, **kw})
    app = FastAPI()
    app.add_exception_handler(IntegrityError, _conflict)
    app.add_exception_handler(DataError, _bad_data)
    app.add_exception_handler(Exception, _unexpected)
    limiter = MemoryLimiter()
    app.add_middleware(RateLimitMiddleware, settings=lambda: settings, limiter=limiter)
    app.add_middleware(BodyLimitMiddleware, settings=lambda: settings)
    app.add_middleware(RequestContextMiddleware)

    @app.get("/ping")
    async def ping():
        return {"ok": True}

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.post("/notes")
    async def notes(body: dict):
        return body

    @app.post("/documents")
    async def upload():
        return {"stored": True}

    @app.get("/boom")
    async def boom():
        raise RuntimeError("secret internal detail")

    @app.get("/race")
    async def race():
        raise IntegrityError("INSERT ...", {}, Exception("duplicate key value violates unique constraint"))

    @app.get("/stream")
    async def stream():
        async def gen():
            for i in range(3):
                yield f"data: {i}\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream")

    return app


def client(app):
    return AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t")


async def test_every_response_has_a_request_id_and_security_headers():
    async with client(make_app()) as c:
        r = await c.get("/ping")
        mine = await c.get("/ping", headers={"X-Request-ID": "web-123_a.b"})
        bad = await c.get("/ping", headers={"X-Request-ID": "has spaces & <tags>"})
        signed_in = await c.get("/ping", headers=AUTH)
    assert len(r.headers["x-request-id"]) == 32 and mine.headers["x-request-id"] == "web-123_a.b"
    assert bad.headers["x-request-id"] != "has spaces & <tags>" and len(bad.headers["x-request-id"]) == 32  # replaced, not echoed
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer" and "app;dur=" in r.headers["server-timing"]
    assert "cache-control" not in r.headers and signed_in.headers["cache-control"] == "no-store"


async def test_unexpected_errors_and_races_are_clean_json_with_the_request_id():
    async with client(make_app()) as c:
        boom = await c.get("/boom", headers={"X-Request-ID": "trace-1"})
        race = await c.get("/race")
    assert boom.status_code == 500 and boom.json()["request_id"] == "trace-1" and boom.headers["x-request-id"] == "trace-1"
    assert "secret internal detail" not in boom.text and "RuntimeError" not in boom.text
    assert race.status_code == 409 and "duplicate key" not in race.text


async def test_body_limits_413_411_and_a_bigger_allowance_for_uploads():
    async with client(make_app()) as c:
        ok = await c.post("/notes", json={"t": "x" * 10})
        big = await c.post("/notes", content=b'{"t":"' + b"x" * 200 + b'"}', headers={"content-type": "application/json"})
        up_ok = await c.post("/documents", content=b"x" * 500, headers={"content-type": "application/octet-stream", **AUTH})
        up_big = await c.post("/documents", content=b"x" * 1500, headers={"content-type": "application/octet-stream", **AUTH})

        async def chunks():
            yield b'{"a":1}'
        chunked = await c.post("/notes", content=chunks(), headers={"content-type": "application/json"})
    assert ok.status_code == 200
    assert big.status_code == 413 and "too large" in big.json()["detail"]
    assert up_ok.status_code == 200 and up_big.status_code == 413
    assert chunked.status_code == 411


async def test_a_nonsense_content_length_is_400():
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        sent.append(m)

    scope = {"type": "http", "method": "POST", "path": "/notes", "headers": [(b"content-length", b"abc")], "query_string": b""}
    await BodyLimitMiddleware(make_app(), settings=lambda: Settings(jwt_secret="x" * 32))(scope, receive, send)
    assert sent[0]["status"] == 400


async def test_signed_in_students_are_limited_one_by_one_with_clear_headers():
    async with client(make_app()) as c:
        first = await c.get("/ping", headers=AUTH)
        rest = [await c.get("/ping", headers=AUTH) for _ in range(4)]
        blocked = await c.get("/ping", headers=AUTH)
        other = await c.get("/ping", headers=OTHER)  # same address, different student
    assert first.headers["x-ratelimit-limit"] == "5" and first.headers["x-ratelimit-remaining"] == "4"
    assert [r.headers["x-ratelimit-remaining"] for r in rest] == ["3", "2", "1", "0"]
    assert blocked.status_code == 429 and 1 <= int(blocked.headers["retry-after"]) <= 60
    assert blocked.headers["x-ratelimit-remaining"] == "0" and "seconds" in blocked.json()["detail"]
    assert blocked.headers["x-request-id"]  # even refusals can be traced
    assert other.status_code == 200 and other.headers["x-ratelimit-remaining"] == "4"


async def test_anonymous_writes_and_uploads_have_their_own_stricter_limits():
    async with client(make_app()) as c:
        anon = [(await c.get("/ping")).status_code for _ in range(4)]
        writes = [(await c.post("/notes", json={}, headers=AUTH)).status_code for _ in range(3)]
        reads_still_ok = await c.get("/ping", headers=AUTH)
        up1 = await c.post("/documents", content=b"x", headers={"content-type": "application/octet-stream", **OTHER})
        up2 = await c.post("/documents", content=b"x", headers={"content-type": "application/octet-stream", **OTHER})
    assert anon == [200, 200, 200, 429]
    assert writes == [200, 200, 429] and reads_still_ok.status_code == 200
    assert up1.status_code == 200 and up2.status_code == 429 and "uploading" in up2.json()["detail"]


async def test_health_and_preflight_are_never_limited_and_the_address_is_a_backstop():
    app = make_app(api_requests_per_minute_ip=4, anonymous_requests_per_minute=100, api_requests_per_minute_token=100)
    async with client(app) as c:
        health = [(await c.get("/health")).status_code for _ in range(10)]
        options = [(await c.options("/ping", headers={"Origin": "http://x", "Access-Control-Request-Method": "GET"})).status_code for _ in range(10)]
        calls = [(await c.get("/ping", headers=AUTH)).status_code for _ in range(6)]
    assert set(health) == {200} and 429 not in options
    assert calls == [200, 200, 200, 200, 429, 429]


async def test_a_broken_limiter_never_takes_the_api_down():
    class Broken:
        async def hit_info(self, *a):
            raise ConnectionError("redis is down")

    app = FastAPI()
    app.add_middleware(RateLimitMiddleware, settings=lambda: Settings(jwt_secret="x" * 32), limiter=Broken())

    @app.get("/ping")
    async def ping():
        return {"ok": True}

    async with client(app) as c:
        r = await c.get("/ping")
    assert r.status_code == 200 and "x-ratelimit-limit" not in r.headers


async def test_streams_are_not_buffered_by_the_middleware():
    sent = []
    app = make_app()
    first = True

    async def receive():
        nonlocal first
        if first:
            first = False
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.sleep(30)  # then the client just stays connected (a busy loop here would hang the response)
        return {"type": "http.disconnect"}

    async def send(m):
        sent.append(m)

    scope = {"type": "http", "method": "GET", "path": "/stream", "headers": [], "query_string": b"", "client": ("1.2.3.4", 1)}
    await app(scope, receive, send)
    bodies = [m for m in sent if m["type"] == "http.response.body" and m.get("body")]
    assert len(bodies) == 3  # three events, three separate writes
