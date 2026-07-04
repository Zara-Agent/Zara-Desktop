"""WebAuthn passkey registration/login: tests the endpoint wiring (request
parsing, credential storage, session issuance), not the WebAuthn library's
own crypto — that's the library's job and it's covered by its own test
suite. verify_registration_response / verify_authentication_response are
monkeypatched to return a stand-in verification result."""
import asyncio
import json
from types import SimpleNamespace

import pytest


def _client(loop=None):
    from aiohttp import web
    from aiohttp.test_utils import TestServer, TestClient
    import auth
    app = web.Application()
    app.router.add_post("/api/auth/register/begin", auth.register_begin)
    app.router.add_post("/api/auth/register/complete", auth.register_complete)
    app.router.add_post("/api/auth/login/begin", auth.login_begin)
    app.router.add_post("/api/auth/login/complete", auth.login_complete)
    return TestClient(TestServer(app), loop=loop)


@pytest.fixture(autouse=True)
def _clean_auth_state(tmp_path, monkeypatch):
    import auth
    monkeypatch.setattr(auth, "_CRED_FILE", tmp_path / "webauthn_credential.json")
    auth._sessions.clear()
    auth._pending_challenge = None
    yield
    auth._sessions.clear()
    auth._pending_challenge = None


async def _register_begin_then_complete(fake_verification):
    import auth
    async with _client() as cl:
        r = await cl.post("/api/auth/register/begin")
        assert r.status == 200
        body = await r.json()
        assert "challenge" in body
        assert auth._pending_challenge is not None

        import unittest.mock as mock
        with mock.patch("auth.verify_registration_response", return_value=fake_verification):
            r = await cl.post("/api/auth/register/complete", data="{}")
        return r, cl


def test_register_begin_rejects_when_already_registered(monkeypatch):
    import auth
    monkeypatch.setattr(auth, "has_credential", lambda: True)

    async def _run():
        async with _client() as cl:
            r = await cl.post("/api/auth/register/begin")
            assert r.status == 409
    asyncio.run(_run())


def test_register_complete_stores_credential_and_sets_session():
    fake = SimpleNamespace(
        credential_id=b"\x01\x02\x03", credential_public_key=b"\xaa\xbb", sign_count=0)

    async def _run():
        r, cl = await _register_begin_then_complete(fake)
        assert r.status == 200
        assert "zara_session" in r.cookies

        import auth
        stored = auth._load_credential()
        assert stored["credential_id"] == "010203"
        assert stored["public_key"] == "aabb"
        assert stored["sign_count"] == 0
    asyncio.run(_run())


def test_register_complete_rejects_bad_verification():
    async def _run():
        import unittest.mock as mock
        import auth
        async with _client() as cl:
            await cl.post("/api/auth/register/begin")
            with mock.patch("auth.verify_registration_response", side_effect=ValueError("bad sig")):
                r = await cl.post("/api/auth/register/complete", data="{}")
            assert r.status == 400
            assert auth._load_credential() is None
    asyncio.run(_run())


def _register_a_credential():
    import auth
    auth._save_credential({"credential_id": "010203", "public_key": "aabb", "sign_count": 5})


def test_login_begin_404_when_no_credential():
    async def _run():
        async with _client() as cl:
            r = await cl.post("/api/auth/login/begin")
            assert r.status == 404
    asyncio.run(_run())


def test_login_begin_returns_options_for_stored_credential():
    _register_a_credential()

    async def _run():
        import auth
        async with _client() as cl:
            r = await cl.post("/api/auth/login/begin")
            assert r.status == 200
            body = await r.json()
            assert "challenge" in body
            assert body["allowCredentials"][0]["id"] == "AQID"  # base64url(0x01 0x02 0x03)
            assert auth._pending_challenge is not None
    asyncio.run(_run())


def test_login_complete_updates_sign_count_and_sets_session():
    _register_a_credential()
    fake = SimpleNamespace(new_sign_count=6)

    async def _run():
        import unittest.mock as mock
        import auth
        async with _client() as cl:
            await cl.post("/api/auth/login/begin")
            with mock.patch("auth.verify_authentication_response", return_value=fake):
                r = await cl.post("/api/auth/login/complete", data="{}")
            assert r.status == 200
            assert "zara_session" in r.cookies
            assert auth._load_credential()["sign_count"] == 6
    asyncio.run(_run())


def test_login_complete_rejects_bad_verification():
    _register_a_credential()

    async def _run():
        import unittest.mock as mock
        import auth
        async with _client() as cl:
            await cl.post("/api/auth/login/begin")
            with mock.patch("auth.verify_authentication_response", side_effect=ValueError("bad sig")):
                r = await cl.post("/api/auth/login/complete", data="{}")
            assert r.status == 401
            assert auth._load_credential()["sign_count"] == 5  # unchanged
    asyncio.run(_run())


def test_login_complete_400_when_no_pending_challenge():
    _register_a_credential()  # credential exists, but login/begin was never called

    async def _run():
        async with _client() as cl:
            r = await cl.post("/api/auth/login/complete", data="{}")
            assert r.status == 400
    asyncio.run(_run())


def test_has_credential_fails_closed_on_corrupted_file():
    import auth
    auth._CRED_FILE.parent.mkdir(parents=True, exist_ok=True)
    auth._CRED_FILE.write_text("not valid json{{{", "utf-8")

    # File exists but can't be parsed: the gate must stay locked (True), not
    # silently reopen (False) just because the content is unreadable.
    assert auth.has_credential() is True
    assert auth._load_credential() is None
