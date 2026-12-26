"""Phase 3 sign-in (ADR-16): crypto helpers, settings, and the OIDC flow against the local mock IdP."""

import asyncio
import base64
import json
import os
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from backend.auth import LOGIN_COOKIE, SESSION_COOKIE
from backend.auth.crypto import EncryptionKeyError, TokenCipher, digest, pkce_challenge, pkce_pair
from backend.auth.oidc import OidcClient, OidcError, identity_from_claims
from backend.auth.routes import safe_return_to
from backend.settings import Settings
from tests.conftest import TEST_DB_URL

KEY = base64.b64encode(os.urandom(32)).decode()
ISSUER = os.environ.get("LEARNTRACK_TEST_OIDC_ISSUER", "http://127.0.0.1:8080/learntrack")
UI = "http://127.0.0.1:8502"


# ---- pure helpers ------------------------------------------------------------------------------
def test_pkce_matches_rfc7636_example():
    assert pkce_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    verifier, challenge = pkce_pair()
    assert 43 <= len(verifier) <= 128 and challenge == pkce_challenge(verifier)


def test_cipher_round_trip_and_binding():
    c = TokenCipher(KEY)
    blob = c.seal({"access_token": "abc"}, aad=b"row-1")
    assert b"abc" not in blob
    assert c.open(blob, aad=b"row-1") == {"access_token": "abc"}
    assert c.seal({"a": 1}, b"x") != c.seal({"a": 1}, b"x")  # fresh nonce each time
    with pytest.raises(ValueError):
        c.open(blob, aad=b"row-2")  # moved to another row
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(ValueError):
        c.open(tampered, aad=b"row-1")
    with pytest.raises(ValueError):
        TokenCipher(base64.b64encode(os.urandom(32)).decode()).open(blob, aad=b"row-1")  # wrong key


@pytest.mark.parametrize("key", [None, "", "not base64!", base64.b64encode(b"short").decode()])
def test_cipher_rejects_bad_keys(key):
    with pytest.raises(EncryptionKeyError):
        TokenCipher(key)


def test_digest_is_not_the_value():
    assert len(digest("sid")) == 32 and digest("sid") != b"sid"


@pytest.mark.parametrize("target, expected", [
    (None, UI),
    (f"{UI}/roadmap", f"{UI}/roadmap"),
    ("https://evil.example/", UI),
    ("http://127.0.0.1:8502@evil.example/", UI),
    ("//evil.example/", UI),
    ("http://127.0.0.1:9999/", UI),
])
def test_return_to_stays_in_the_ui(target, expected):
    assert safe_return_to(target, UI) == expected


def test_dev_login_defaults_off_when_oidc_is_configured():
    assert Settings(_env_file=None).dev_login_enabled is True
    assert Settings(_env_file=None, oidc_issuer_url=ISSUER).dev_login_enabled is False
    assert Settings(_env_file=None, oidc_issuer_url=ISSUER, dev_login=True).dev_login_enabled is True


def test_oidc_without_key_refuses_to_start():
    from backend.api.app import create_app

    with pytest.raises(EncryptionKeyError):
        create_app(Settings(_env_file=None, oidc_issuer_url=ISSUER, oidc_client_id="x"))


def test_bare_requirement_env_names_are_read(monkeypatch):
    monkeypatch.setenv("OIDC_ISSUER_URL", ISSUER)
    monkeypatch.setenv("OIDC_CLIENT_ID", "cid")
    monkeypatch.setenv("SESSION_ENCRYPTION_KEY", KEY)
    s = Settings(_env_file=None)
    assert (s.oidc_issuer_url, s.oidc_client_id, s.session_encryption_key) == (ISSUER, "cid", KEY)


# ---- API: dev header switched off ------------------------------------------------------------------
def test_dev_header_rejected_when_dev_login_off(api_client):
    from fastapi.testclient import TestClient

    from backend.api.app import create_app

    assert api_client.get("/api/v1/me", headers={"X-Dev-User": "alex"}).status_code == 200
    with TestClient(create_app(Settings(_env_file=None, database_url=TEST_DB_URL, dev_login=False))) as c:
        assert c.get("/api/v1/me", headers={"X-Dev-User": "alex"}).status_code == 401
        assert c.get("/api/v1/dev/personas").status_code == 404
        assert c.get("/auth/login").status_code == 404  # OIDC not configured either
        assert c.get("/auth/config").json() == {"oidc": False, "dev_login": False, "issuer": None,
                                                "login_url": None, "logout_url": None}


# ---- full OIDC flow against the mock IdP --------------------------------------------------------------
def _idp_up() -> bool:
    try:
        return httpx.get(f"{ISSUER}/.well-known/openid-configuration", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


@pytest.fixture(scope="module")
def oidc_client(api_client):
    if not _idp_up():
        if os.environ.get("LEARNTRACK_REQUIRE_SERVICES"):
            pytest.fail("Mock IdP not reachable.")
        pytest.skip("Mock IdP not reachable; run `docker compose --profile oidc up -d` (see README).")
    from fastapi.testclient import TestClient

    from backend.api.app import create_app

    settings = Settings(_env_file=None, database_url=TEST_DB_URL, oidc_issuer_url=ISSUER,
                        oidc_client_id="learntrack-local", session_encryption_key=KEY,
                        public_api_url="http://testserver", ui_url=UI, cookie_secure=False)
    with TestClient(create_app(settings)) as c:
        yield c


def _set_cookie(c, name: str, value: str) -> None:
    """Replace a cookie in the TestClient jar (set() alone would add a second one)."""
    domain = next((ck.domain for ck in c.cookies.jar if ck.name == name), "testserver.local")
    c.cookies.delete(name)
    c.cookies.set(name, value, domain=domain)


def _sign_in(c, username: str, claims: dict) -> tuple[str, str]:
    """Run login -> IdP form -> callback. Returns (callback_url, session id)."""
    r = c.get("/auth/login", params={"return_to": f"{UI}/roadmap"}, follow_redirects=False)
    assert r.status_code == 303 and r.cookies.get(LOGIN_COOKIE)
    authorize = r.headers["location"]
    q = parse_qs(urlsplit(authorize).query)
    assert q["code_challenge_method"] == ["S256"] and q["redirect_uri"] == ["http://testserver/auth/callback"]
    idp = httpx.post(authorize, data={"username": username, "claims": json.dumps(claims)}, follow_redirects=False)
    assert idp.status_code in (302, 303), idp.text[:200]
    callback = idp.headers["location"]
    r = c.get(callback.replace("http://testserver", ""), follow_redirects=False)
    assert r.status_code == 303, r.text
    assert r.headers["location"] == f"{UI}/roadmap"
    sid = r.cookies.get(SESSION_COOKIE)
    assert sid
    return callback, sid


def test_oidc_sign_in_creates_user_and_session(oidc_client):
    c = oidc_client
    callback, sid = _sign_in(c, "pat-test", {"email": "pat@example.test", "name": "Pat Test"})

    me = c.get("/api/v1/me", headers={"X-Session-Id": sid})
    assert me.status_code == 200
    assert me.json()["onboarded"] is False and me.json()["display_name"] == "Pat Test"
    # A fresh user starts with an empty workspace in their own tenant.
    assert c.get("/api/v1/activities", headers={"X-Session-Id": sid}).json() == []

    # The cookie alone does not authenticate API calls (CSRF guard); the jar sends it here.
    assert any(ck.name == SESSION_COOKIE and ck.value == sid for ck in c.cookies.jar)
    assert c.get("/api/v1/me").status_code == 401

    # A callback can be used once.
    _set_cookie(c, LOGIN_COOKIE, parse_qs(urlsplit(callback).query)["state"][0])
    assert c.get(callback.replace("http://testserver", ""), follow_redirects=False).status_code == 400

    # Same identity again -> same user, new session.
    _, sid2 = _sign_in(c, "pat-test", {"email": "pat@example.test", "name": "Pat Test"})
    assert sid2 != sid
    assert c.get("/api/v1/me", headers={"X-Session-Id": sid2}).json()["id"] == me.json()["id"]

    # Sign out ends the session that the cookie names.
    _set_cookie(c, SESSION_COOKIE, sid2)
    r = c.get("/auth/logout", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == UI
    assert c.get("/api/v1/me", headers={"X-Session-Id": sid2}).status_code == 401
    assert c.get("/api/v1/me", headers={"X-Session-Id": sid}).status_code == 200  # other session untouched


def test_session_row_holds_only_hash_and_ciphertext(oidc_client):
    from sqlalchemy import select

    from backend.db import make_engine, make_sessionmaker
    from backend.models import AuthSession

    _, sid = _sign_in(oidc_client, "row-check", {"email": "row@example.test"})

    async def load():
        engine = make_engine(TEST_DB_URL)
        async with make_sessionmaker(engine)() as s:
            row = await s.scalar(select(AuthSession).where(AuthSession.sid_hash == digest(sid)))
        await engine.dispose()
        return row

    row = asyncio.run(load())
    assert row is not None and sid.encode() not in row.tokens
    tokens = TokenCipher(KEY).open(row.tokens, aad=row.sid_hash)
    assert tokens["id_token"] and tokens["access_token"]

    async def verify(nonce):
        async with httpx.AsyncClient() as http:
            client = OidcClient(http, ISSUER, "learntrack-local", None, "http://testserver/auth/callback", "openid")
            return await client.verify_id_token(tokens["id_token"], nonce)

    with pytest.raises(OidcError):
        asyncio.run(verify("not-the-nonce"))

    async def verify_other_client():
        async with httpx.AsyncClient() as http:
            client = OidcClient(http, ISSUER, "someone-else", None, "http://testserver/auth/callback", "openid")
            return await client.verify_id_token(tokens["id_token"], "whatever")

    with pytest.raises(OidcError):
        asyncio.run(verify_other_client())


def test_callback_refuses_a_state_from_another_browser(oidc_client):
    c = oidc_client
    r = c.get("/auth/login", follow_redirects=False)
    authorize = r.headers["location"]
    idp = httpx.post(authorize, data={"username": "victim", "claims": "{}"}, follow_redirects=False)
    _set_cookie(c, LOGIN_COOKIE, "some-other-state")
    r = c.get(idp.headers["location"].replace("http://testserver", ""), follow_redirects=False)
    assert r.status_code == 400 and SESSION_COOKIE not in r.cookies


# ---- which emails count as verified (ADR-18; Entra: docs/ENTRA.md) ------------------------------------
ENTRA = "https://login.microsoftonline.com/00000000-0000-0000-0000-000000000000/v2.0"


@pytest.mark.parametrize("claims, verified", [
    ({"email": "pat@kestrel.example", "email_verified": True}, True),         # OIDC standard (Google, Okta, mock)
    ({"email": "pat@kestrel.example", "xms_edov": True}, True),               # Entra optional claim
    ({"email": "pat@kestrel.example", "xms_edov": "true"}, True),             # same, sent as a string
    ({"email": "pat@kestrel.example", "email_verified": "True"}, True),
    ({"email": "pat@kestrel.example"}, False),                                # Entra without xms_edov
    ({"email": "pat@kestrel.example", "xms_edov": False}, False),
    ({"email": "pat@kestrel.example", "email_verified": False, "xms_edov": "false"}, False),
    ({"email": "pat@kestrel.example", "email_verified": 1}, False),           # only a real true counts
    ({"preferred_username": "pat@kestrel.example", "xms_edov": True}, False),  # a UPN is never a verified email
    ({"email": "", "email_verified": True}, False),
])
def test_verified_email_needs_the_email_claim_and_a_provider_flag(claims, verified):
    ident = identity_from_claims(ENTRA, {"sub": "abc", **claims})
    assert ident.email_verified is verified


def test_entra_identity_falls_back_to_the_upn_for_display_only():
    ident = identity_from_claims(ENTRA, {"sub": "abc", "preferred_username": "pat@contoso.example", "name": "Pat"})
    assert (ident.issuer, ident.subject, ident.email, ident.name) == (ENTRA, "abc", "pat@contoso.example", "Pat")
    assert ident.email_verified is False


@pytest.mark.parametrize("claims,verified", [
    ({"email": "pat@ehlo.example"}, True),
    ({"email": "Pat@EHLO.example"}, True),
    ({"email": "pat@ehlo.example", "email_verified": False}, False),  # the provider says no
    ({"email": "pat@other.example"}, False),
    ({"email": "pat@sub.ehlo.example"}, False),  # exact domains only
    ({"email": "ehlo.example@other.example"}, False),
    ({"preferred_username": "pat@ehlo.example"}, False),  # never without an email claim
])
def test_a_trusted_domain_counts_as_verified(claims, verified):
    ident = identity_from_claims(ENTRA, {"sub": "abc", **claims}, frozenset({"ehlo.example"}))
    assert ident.email_verified is verified


def test_no_domain_is_trusted_by_default():
    assert not identity_from_claims(ENTRA, {"sub": "abc", "email": "pat@ehlo.example"}).email_verified
    assert Settings().oidc_trusted_email_domain_set == frozenset()
    listed = Settings(oidc_trusted_email_domains=" Ehlo.example, ,other.example ")
    assert listed.oidc_trusted_email_domain_set == {"ehlo.example", "other.example"}
