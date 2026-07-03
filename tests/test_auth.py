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
