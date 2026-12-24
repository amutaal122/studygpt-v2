import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.auth import decode_token
from app.config import Settings
from tests.conftest import SECRET, make_token

KEY = ec.generate_private_key(ec.SECP256R1())


class FakeKey:
    key = KEY.public_key()


class FakeClient:
    def get_signing_key_from_jwt(self, token):
        return FakeKey()


def es_token(**over):
    claims = {"sub": "u1", "aud": "authenticated", "exp": int(time.time()) + 600, **over}
    return jwt.encode(claims, KEY, algorithm="ES256", headers={"kid": "k1"})


def settings(**kw):
    return Settings(jwt_secret=SECRET, **kw)


@pytest.fixture(autouse=True)
def fake_jwks(monkeypatch):
    monkeypatch.setattr("app.auth._jwks_client", lambda url: FakeClient())


async def test_es256_accepted_only_when_jwks_configured():
    ok = await decode_token(es_token(), settings(jwt_jwks_url="http://x/jwks"))
    assert ok["sub"] == "u1"
    with pytest.raises(jwt.PyJWTError):
        await decode_token(es_token(), settings())


async def test_hs256_still_works_and_issuer_is_enforced():
    assert (await decode_token(make_token(), settings()))["sub"] == "user-1"
    with pytest.raises(jwt.PyJWTError):
        await decode_token(es_token(iss="http://evil"), settings(jwt_jwks_url="http://x", jwt_issuer="http://good"))
    assert (await decode_token(es_token(iss="http://good"), settings(jwt_jwks_url="http://x", jwt_issuer="http://good")))["sub"] == "u1"


async def test_bad_signature_expired_and_none_alg_rejected():
    other = ec.generate_private_key(ec.SECP256R1())
    forged = jwt.encode({"sub": "u1", "aud": "authenticated", "exp": int(time.time()) + 60}, other, algorithm="ES256")
    s = settings(jwt_jwks_url="http://x")
    for tok in (forged, es_token(exp=int(time.time()) - 5),
                jwt.encode({"sub": "u1", "aud": "authenticated", "exp": int(time.time()) + 60}, None, algorithm="none")):
        with pytest.raises(jwt.PyJWTError):
            await decode_token(tok, s)


async def test_cors_allows_frontend_origin_only(client):
    ok = await client.options("/me/usage", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET",
                                                 "Access-Control-Request-Headers": "authorization"})
    bad = await client.options("/me/usage", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert "access-control-allow-origin" not in bad.headers
