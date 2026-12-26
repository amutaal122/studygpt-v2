from sqlalchemy import update

from app.entitlements import record_usage, require_feature
from app.models import Plan, User
from tests.conftest import make_token


async def test_health(client):
    assert (await client.get("/health")).json() == {"status": "ok"}


async def test_requires_auth(client):
    assert (await client.get("/me/usage")).status_code == 401


async def test_rejects_bad_and_expired_tokens(client):
    bad = {"Authorization": f"Bearer {make_token(secret='x' * 32)}"}
    expired = {"Authorization": f"Bearer {make_token(exp_in=-10)}"}
    assert (await client.get("/me/usage", headers=bad)).status_code == 401
    assert (await client.get("/me/usage", headers=expired)).status_code == 401


async def test_new_user_gets_free_plan(client, auth):
    r = await client.get("/me/usage", headers=auth)
    assert r.status_code == 200
    body = r.json()
    assert body["plan"] == "free"
    assert body["tokens_used"] == 0
    assert body["tokens_cap"] == 1_500_000


async def test_upload_ok_and_idempotent(client, auth):
    files = {"file": ("notes.txt", b"hello world", "text/plain")}
    r1 = await client.post("/documents", headers=auth, files=files)
    assert r1.status_code == 201
    r2 = await client.post("/documents", headers=auth, files={"file": ("copy.txt", b"hello world", "text/plain")})
    assert r2.json()["id"] == r1.json()["id"]
    assert len((await client.get("/documents", headers=auth)).json()) == 1


async def test_upload_rejects_bad_extension_and_empty(client, auth):
    r = await client.post("/documents", headers=auth, files={"file": ("evil.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 415
    r = await client.post("/documents", headers=auth, files={"file": ("a.txt", b"", "text/plain")})
    assert r.status_code == 400


async def test_upload_sanitizes_path_traversal(client, auth):
    r = await client.post("/documents", headers=auth, files={"file": ("../../etc/passwd.txt", b"x", "text/plain")})
    assert r.status_code == 201
    assert "/" not in r.json()["filename"] and ".." not in r.json()["filename"]


async def test_upload_over_plan_size_returns_402(client, sessionmaker, auth):
    await client.get("/me/usage", headers=auth)  # provision user
    async with sessionmaker() as s:
        await s.execute(update(Plan).where(Plan.code == "free").values(max_file_mb=1))
        await s.commit()
    big = b"a" * (1024 * 1024 + 1)
    r = await client.post("/documents", headers=auth, files={"file": ("big.txt", big, "text/plain")})
    assert r.status_code == 402
    assert r.json()["detail"]["upgrade"] is True


async def test_document_count_limit(client, sessionmaker, auth):
    await client.get("/me/usage", headers=auth)
    async with sessionmaker() as s:
        await s.execute(update(Plan).where(Plan.code == "free").values(max_documents=1))
        await s.commit()
    assert (await client.post("/documents", headers=auth, files={"file": ("a.txt", b"1", "text/plain")})).status_code == 201
    assert (await client.post("/documents", headers=auth, files={"file": ("b.txt", b"2", "text/plain")})).status_code == 402


async def test_entitlement_feature_and_quota(sessionmaker):
    async with sessionmaker() as s:
        s.add(User(id="u1", plan_code="free"))
        await s.commit()
        user = await s.get(User, "u1")
        from app.config import Settings
        settings = Settings(jwt_secret="x" * 32, key_encryption_key=None)  # no own keys: plan caps apply
        _check = require_feature("chat")

        from app.ratelimit import NoLimiter

        async def check(user, session):
            return await _check(user=user, session=session, settings=settings, limiter=NoLimiter())

        assert await check(user=user, session=s) is user  # allowed

        from fastapi import HTTPException
        import pytest

        with pytest.raises(HTTPException) as e:
            await require_feature("notes_ai")(user=user, session=s, settings=settings, limiter=NoLimiter())
        assert e.value.status_code == 402

        await record_usage(s, "u1", "chat", "test-model", 900_000, 600_001)  # over the 1.5M cap
        with pytest.raises(HTTPException) as e:
            await check(user=user, session=s)
        assert e.value.status_code == 429
