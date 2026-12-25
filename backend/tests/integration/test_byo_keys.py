import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.config import Settings
from app.llm import byo
from app.main import app
from app.models import UsageLedger, User, UserApiKey
from app.routers.chat import get_llm_router
from app.routers.keys import get_key_verifier
from tests.fakes import ScriptedProvider
from tests.integration.test_chat import SECRET, hdr, make_client

KEK = Fernet.generate_key().decode()
GROQ_KEY = "gsk_test_ABCDEFGHIJ1234"


def verifier(outcome=None):
    calls = []

    async def _verify(provider, key):
        calls.append((provider, key))
        if outcome:
            raise outcome()
    _verify.calls = calls
    return _verify


async def test_save_list_replace_delete_and_the_key_is_never_returned(pg_sessionmaker, tmp_path):
    v = verifier()
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [], key_encryption_key=KEK) as c:
            app.dependency_overrides[get_key_verifier] = lambda: v
            saved = await c.put("/me/keys/groq", headers=hdr(), json={"api_key": f"  {GROQ_KEY} "})
            replaced = await c.put("/me/keys/groq", headers=hdr(), json={"api_key": "gsk_other_key_9999"})
            await c.put("/me/keys/gemini", headers=hdr(), json={"api_key": "AIzaSyTestKey0000"})
            listed = (await c.get("/me/keys", headers=hdr())).json()
            theirs = (await c.get("/me/keys", headers=hdr("mallory"))).json()
            await c.delete("/me/keys/groq", headers=hdr("mallory"))  # removes nothing of alice's
            gone = await c.delete("/me/keys/gemini", headers=hdr())
            after = (await c.get("/me/keys", headers=hdr())).json()
            bad_provider = await c.put("/me/keys/openai", headers=hdr(), json={"api_key": GROQ_KEY})
            spaced = await c.put("/me/keys/groq", headers=hdr(), json={"api_key": "gsk with spaces inside"})
            anon = await c.get("/me/keys")
    finally:
        app.dependency_overrides.clear()
    assert saved.status_code == 200 and saved.json() == {"provider": "groq", "hint": "1234", "usable": True}
    assert v.calls[0] == ("groq", GROQ_KEY)  # trimmed before checking
    assert replaced.json()["hint"] == "9999"
    assert listed == {"enabled": True, "keys": [{"provider": "groq", "hint": "9999", "usable": True},
                                                {"provider": "gemini", "hint": "0000", "usable": True}]}
    assert GROQ_KEY not in str(listed) and theirs == {"enabled": True, "keys": []}
    assert gone.status_code == 204 and [k["provider"] for k in after["keys"]] == ["groq"]
    assert bad_provider.status_code == 422 and spaced.status_code == 422 and anon.status_code == 401
    async with pg_sessionmaker() as s:
        rows = (await s.execute(select(UserApiKey))).scalars().all()
    assert len(rows) == 1 and "gsk_other_key_9999" not in rows[0].key_encrypted  # encrypted at rest


async def test_rejected_unreachable_and_disabled(pg_sessionmaker, tmp_path):
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [], key_encryption_key=KEK) as c:
            app.dependency_overrides[get_key_verifier] = lambda: verifier(byo.InvalidKey)
            rejected = await c.put("/me/keys/groq", headers=hdr(), json={"api_key": GROQ_KEY})
            app.dependency_overrides[get_key_verifier] = lambda: verifier(byo.VerifyUnavailable)
            unreachable = await c.put("/me/keys/groq", headers=hdr(), json={"api_key": GROQ_KEY})
            listed = (await c.get("/me/keys", headers=hdr())).json()
        async with await make_client(pg_sessionmaker, tmp_path, []) as c:  # no encryption key configured
            app.dependency_overrides[get_key_verifier] = lambda: verifier()
            disabled = await c.put("/me/keys/groq", headers=hdr(), json={"api_key": GROQ_KEY})
            disabled_list = (await c.get("/me/keys", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert rejected.status_code == 400 and unreachable.status_code == 502 and listed["keys"] == []
    assert GROQ_KEY not in rejected.text
    assert disabled.status_code == 503 and disabled_list == {"enabled": False, "keys": []}


async def _exhaust_quota(maker, user_id="alice"):
    async with maker() as s:
        if await s.get(User, user_id) is None:
            s.add(User(id=user_id, plan_code="free"))
            await s.flush()
        s.add(UsageLedger(user_id=user_id, feature="chat", model="groq/m", tokens_in=1_000_000, tokens_out=1))
        s.add(UsageLedger(user_id=user_id, feature="chat", model="byo-groq/m", tokens_in=999_999, tokens_out=0))
        await s.commit()


async def test_own_key_skips_the_caps_and_own_usage_never_counts(pg_sessionmaker, tmp_path):
    await _exhaust_quota(pg_sessionmaker)
    llm = ScriptedProvider(["Better text."])
    try:
        async with await make_client(pg_sessionmaker, tmp_path, [llm], key_encryption_key=KEK) as c:
            app.dependency_overrides[get_key_verifier] = lambda: verifier()
            nid = (await c.post("/notes", headers=hdr(), json={"title": "t", "content": "x"})).json()["id"]
            blocked = await c.post(f"/notes/{nid}/assist", headers=hdr(), json={"action": "fix", "text": "teh cell"})
            usage_before = (await c.get("/me/usage", headers=hdr())).json()
            await c.put("/me/keys/groq", headers=hdr(), json={"api_key": GROQ_KEY})
            allowed = await c.post(f"/notes/{nid}/assist", headers=hdr(), json={"action": "fix", "text": "teh cell"})
            usage_after = (await c.get("/me/usage", headers=hdr())).json()
    finally:
        app.dependency_overrides.clear()
    assert blocked.status_code == 429 and allowed.status_code == 200
    assert usage_before["tokens_used"] == 1_000_001  # the byo-groq row is not counted
    assert usage_before["own_keys"] == [] and usage_after["own_keys"] == ["groq"]


async def test_router_uses_own_keys_in_order_and_survives_a_changed_encryption_key(pg_sessionmaker, tmp_path):
    settings = Settings(jwt_secret=SECRET, key_encryption_key=KEK)
    async with pg_sessionmaker() as s:
        s.add(User(id="bob", plan_code="free"))
        await s.flush()
        s.add(UserApiKey(user_id="bob", provider="openrouter", key_encrypted=byo.encrypt(settings, "sk-or-1111"), hint="1111"))
        s.add(UserApiKey(user_id="bob", provider="groq", key_encrypted=byo.encrypt(settings, "gsk_2222"), hint="2222"))
        await s.commit()
        user = await s.get(User, "bob")
        r1 = await get_llm_router(user, s, settings)
        r2 = await get_llm_router(user, s, settings)
        rotated = Settings(jwt_secret=SECRET, key_encryption_key=Fernet.generate_key().decode())
        stale = await byo.list_keys(s, "bob", rotated)
        none_left = await byo.user_router(s, "bob", rotated)
        disabled = await byo.user_router(s, "bob", Settings(jwt_secret=SECRET))
    assert [p.name for p in r1.providers] == ["byo-groq", "byo-openrouter"] and r1 is r2  # cached per user
    assert [(k.provider, k.usable) for k in stale] == [("groq", False), ("openrouter", False)]
    assert none_left is None and disabled is None


@pytest.mark.parametrize("provider,responses,expect", [
    ("groq", [200], None),
    ("groq", [401], byo.InvalidKey),
    ("gemini", [403], byo.InvalidKey),
    ("openrouter", [404, 200], None),  # first endpoint moved: the second one is tried
    ("groq", [500], byo.VerifyUnavailable),
])
async def test_verify_key_against_provider_responses(provider, responses, expect):
    seen = []

    def handler(request: httpx.Request):
        seen.append((str(request.url), request.headers["Authorization"]))
        return httpx.Response(responses[len(seen) - 1], json={})
    t = httpx.MockTransport(handler)
    if expect:
        with pytest.raises(expect):
            await byo.verify_key(provider, "k-123456789", transport=t)
    else:
        await byo.verify_key(provider, "k-123456789", transport=t)
    assert all(auth == "Bearer k-123456789" for _, auth in seen) and len(seen) == len(responses)
