"""Code sign-in with HttpOnly cookies. Supabase is faked, so nothing is emailed."""

import base64
import hashlib
import json

import httpx

from app.main import app
from app.ratelimit import MemoryLimiter, get_limiter
from app.routers.session import get_auth_transport
from tests.conftest import make_token
from tests.integration.test_chat import make_client

ORIGIN = {"Origin": "http://localhost:3000"}
EMAIL = "a@lums.edu.pk"


def supabase(seen: list):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        seen.append((request.url.path, body))
        if request.url.path.endswith("/verify") and body["token"] != "123456":
            return httpx.Response(403, json={"error_code": "otp_expired"})
        if "auth_code" in body:
            if body["auth_code"] != "linkcode123":
                return httpx.Response(404, json={})
        elif request.url.path.endswith("/token") and body["refresh_token"] != "good":
            return httpx.Response(400, json={})
        if request.url.path.endswith(("/verify", "/token")):
            return httpx.Response(200, json={"access_token": make_token("alice", email=EMAIL), "refresh_token": "good",
                                             "expires_in": 3600, "user": {"id": "alice", "email": EMAIL}})
        return httpx.Response(200, json={})

    return httpx.MockTransport(handler)


async def client(pg_sessionmaker, tmp_path, seen):
    c = await make_client(pg_sessionmaker, tmp_path, [], supabase_url="https://x.supabase.co", supabase_key="public")
    limiter = MemoryLimiter(clock=lambda: 1000.0)
    app.dependency_overrides[get_auth_transport] = lambda: supabase(seen)
    app.dependency_overrides[get_limiter] = lambda: limiter
    return c


async def test_code_sign_in_sets_httponly_cookies_that_open_the_api(pg_sessionmaker, tmp_path):
    seen: list = []
    try:
        async with await client(pg_sessionmaker, tmp_path, seen) as c:
            assert (await c.get("/auth/session")).json() == {"user": None}
            assert (await c.post("/auth/otp/request", json={"email": " A@LUMS.edu.pk "}, headers=ORIGIN)).status_code == 204
            bad = await c.post("/auth/otp/verify", json={"email": EMAIL, "code": "000000"}, headers=ORIGIN)
            assert bad.status_code == 400 and not bad.cookies
            r = await c.post("/auth/otp/verify", json={"email": EMAIL, "code": "123456"}, headers=ORIGIN)
            cookies = r.headers.get_list("set-cookie")
            assert len(cookies) == 2 and all("HttpOnly" in x and "SameSite=lax" in x for x in cookies)
            assert "good" not in r.text and "access_token" not in r.text  # tokens never reach the page
            assert (await c.get("/notes")).status_code == 200  # no Authorization header: the cookie does it
            assert (await c.get("/auth/session")).json()["user"]["email"] == EMAIL
            note = {"title": "t", "content": "c"}
            assert (await c.post("/notes", json=note)).status_code == 403  # no Origin
            assert (await c.post("/notes", json=note, headers={"Origin": "https://evil.example"})).status_code == 403
            assert (await c.post("/notes", json=note, headers=ORIGIN)).status_code == 201
            out = await c.post("/auth/logout", headers=ORIGIN)
            assert out.status_code == 204 and (await c.get("/notes")).status_code == 401
    finally:
        app.dependency_overrides.clear()
    path, sent = seen[0]
    assert path == "/auth/v1/otp" and sent["email"] == EMAIL and sent["code_challenge_method"] == "s256"


async def test_the_emailed_link_signs_in_only_the_browser_that_asked(pg_sessionmaker, tmp_path):
    seen: list = []
    link = {"code": "linkcode123"}
    try:
        async with await client(pg_sessionmaker, tmp_path, seen) as c:
            other = await c.post("/auth/link/verify", json=link, headers=ORIGIN)
            assert other.status_code == 400 and not seen  # no secret here: Supabase is not even asked
            await c.post("/auth/otp/request", json={"email": EMAIL}, headers=ORIGIN)
            verifier = c.cookies["sg_verifier"]
            assert (await c.post("/auth/link/verify", json={"code": "wrongcode99"}, headers=ORIGIN)).status_code == 400
            assert (await c.post("/auth/link/verify", json=link)).status_code == 403  # no Origin
            assert (await c.post("/auth/link/verify", json=link, headers=ORIGIN)).status_code == 200
            assert (await c.get("/auth/session")).json()["user"]["email"] == EMAIL
            assert "sg_verifier" not in c.cookies
    finally:
        app.dependency_overrides.clear()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    assert seen[0][1]["code_challenge"] == challenge
    assert seen[-1] == ("/auth/v1/token", {"auth_code": "linkcode123", "code_verifier": verifier})


async def test_refresh_renews_or_ends_the_session_without_looping(pg_sessionmaker, tmp_path):
    seen: list = []
    try:
        async with await client(pg_sessionmaker, tmp_path, seen) as c:
            c.cookies.set("sg_refresh", "good")
            assert (await c.get("/auth/session")).json()["user"]["id"] == "alice"  # access cookie had lapsed
            c.cookies.clear()
            c.cookies.set("sg_refresh", "stale")
            assert (await c.get("/auth/session")).json() == {"user": None}
            c.cookies.clear()
            assert (await c.post("/auth/refresh", headers=ORIGIN)).status_code == 401
    finally:
        app.dependency_overrides.clear()


async def test_signing_out_after_the_access_cookie_lapsed_still_ends_the_session(pg_sessionmaker, tmp_path):
    seen: list = []
    try:
        async with await client(pg_sessionmaker, tmp_path, seen) as c:
            c.cookies.set("sg_refresh", "good")
            assert (await c.post("/auth/logout", headers=ORIGIN)).status_code == 204
    finally:
        app.dependency_overrides.clear()
    assert [p.rsplit("/", 1)[1] for p, _ in seen] == ["token", "logout"]


async def test_codes_cannot_be_requested_or_guessed_without_limit(pg_sessionmaker, tmp_path):
    seen: list = []
    try:
        async with await client(pg_sessionmaker, tmp_path, seen) as c:
            sends = [(await c.post("/auth/otp/request", json={"email": EMAIL}, headers=ORIGIN)).status_code for _ in range(6)]
            tries = [(await c.post("/auth/otp/verify", json={"email": EMAIL, "code": "000000"}, headers=ORIGIN)).status_code
                     for _ in range(9)]
            short = await c.post("/auth/otp/verify", json={"email": "b@x.edu.pk", "code": "12345"}, headers=ORIGIN)
    finally:
        app.dependency_overrides.clear()
    assert sends == [204] * 5 + [429] and tries == [400] * 8 + [429] and short.status_code == 422
