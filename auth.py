"""auth.py — WebAuthn (passkey) login for the orb's web UI, for when it's
reachable beyond loopback (e.g. bound to a Tailscale IP for phone/laptop
access). Single-user: exactly one credential is expected, stored on disk.

A successful registration or login issues a session cookie. web_server.py's
_auth middleware treats this as ADDITIVE and OPT-IN: until a passkey is
registered (auth.has_credential() is False), the app behaves exactly as it
does today (loopback + per-launch token). Optional dependency — if the
`webauthn` package isn't installed, web_server.py skips wiring these routes
entirely and nothing else changes.

  POST /api/auth/register/begin     -> registration options (challenge)
  POST /api/auth/register/complete  -> verify + store the passkey
  POST /api/auth/login/begin        -> authentication options (challenge)
  POST /api/auth/login/complete     -> verify + issue session cookie
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import time
from pathlib import Path
from typing import Optional

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

logger = logging.getLogger("zara-orb.auth")

# Override both when serving over Tailscale — RP_ID must match the hostname
# the browser actually navigates to, and ORIGIN must match exactly (scheme +
# host + port) or verification fails by design (that's the point of WebAuthn).
RP_ID = os.environ.get("ZARA_RP_ID", "localhost")
RP_NAME = "Zara"
ORIGIN = os.environ.get("ZARA_ORIGIN", "http://localhost:8079")
_SECURE_COOKIE = ORIGIN.startswith("https://")

_DATA_DIR = Path(os.environ.get("AGENT_DATA_DIR", str(Path.home() / ".zara-orb" / "agent_data")))
_CRED_FILE = _DATA_DIR.parent / "webauthn_credential.json"

SESSION_COOKIE = "zara_session"
_SESSION_TTL = 60 * 60 * 24 * 30  # 30 days

_sessions: dict[str, float] = {}            # token -> expiry (unix time)
_pending_challenge: Optional[bytes] = None  # single in-flight challenge (single-user)


def _load_credential() -> Optional[dict]:
    if not _CRED_FILE.exists():
        return None
    try:
        return json.loads(_CRED_FILE.read_text("utf-8"))
    except Exception:
        logger.warning(
            "credential file %s exists but could not be parsed; treating as "
            "unreadable (not absent) so the auth gate stays locked rather "
            "than silently reopening — delete the file to re-enroll",
            _CRED_FILE, exc_info=True)
        return None


def _save_credential(cred: dict) -> None:
    _CRED_FILE.parent.mkdir(parents=True, exist_ok=True)
    _CRED_FILE.write_text(json.dumps(cred), "utf-8")


def has_credential() -> bool:
    # Checks file presence, not parseability: a corrupted (not missing)
    # credential file must keep the gate locked (fail closed) rather than
    # having _load_credential's None collapse "no credential" and "broken
    # credential" into the same, gate-opening outcome.
    return _CRED_FILE.exists()


def _new_session() -> str:
    token = secrets.token_urlsafe(32)
    _sessions[token] = time.time() + _SESSION_TTL
    return token


def is_valid_session(token: Optional[str]) -> bool:
    if not token:
        return False
    exp = _sessions.get(token)
    if exp is None:
        return False
    if exp < time.time():
        del _sessions[token]
        return False
    return True


async def register_begin(request):
    from aiohttp import web
    global _pending_challenge
    if has_credential():
        return web.json_response({"error": "already registered"}, status=409)
    options = generate_registration_options(
        rp_id=RP_ID, rp_name=RP_NAME, user_name="owner",
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.PREFERRED),
    )
    _pending_challenge = options.challenge
    return web.Response(text=options_to_json(options), content_type="application/json")


async def register_complete(request):
    from aiohttp import web
    global _pending_challenge
    # Claim-and-clear the challenge BEFORE the `await` below, not in a
    # `finally` after it — otherwise two concurrent requests can both read a
    # non-None challenge before either clears it (TOCTOU), race the same
    # challenge through verification, and both succeed.
    challenge, _pending_challenge = _pending_challenge, None
    if challenge is None:
        return web.json_response({"error": "no pending registration"}, status=400)
    body = await request.text()
    try:
        verification = verify_registration_response(
            credential=body, expected_challenge=challenge,
            expected_rp_id=RP_ID, expected_origin=ORIGIN)
    except Exception as e:  # noqa: BLE001
        logger.warning("registration verify failed: %s", e)
        return web.json_response({"error": "verification failed"}, status=400)
    _save_credential({
        "credential_id": verification.credential_id.hex(),
        "public_key": verification.credential_public_key.hex(),
        "sign_count": verification.sign_count,
    })
    resp = web.json_response({"ok": True})
    resp.set_cookie(SESSION_COOKIE, _new_session(), max_age=_SESSION_TTL,
                     httponly=True, samesite="Strict", secure=_SECURE_COOKIE)
    return resp


async def login_begin(request):
    from aiohttp import web
    global _pending_challenge
    cred = _load_credential()
    if cred is None:
        return web.json_response({"error": "no credential registered"}, status=404)
    options = generate_authentication_options(
        rp_id=RP_ID,
        allow_credentials=[PublicKeyCredentialDescriptor(id=bytes.fromhex(cred["credential_id"]))],
        user_verification=UserVerificationRequirement.PREFERRED)
    _pending_challenge = options.challenge
    return web.Response(text=options_to_json(options), content_type="application/json")


async def login_complete(request):
    from aiohttp import web
    global _pending_challenge
    cred = _load_credential()
    # Claim-and-clear before the `await` below, same reasoning as
    # register_complete: prevents two concurrent requests from both racing
    # the same challenge through verification.
    challenge, _pending_challenge = _pending_challenge, None
    if cred is None or challenge is None:
        return web.json_response({"error": "no pending login"}, status=400)
    body = await request.text()
    try:
        verification = verify_authentication_response(
            credential=body, expected_challenge=challenge,
            expected_rp_id=RP_ID, expected_origin=ORIGIN,
            credential_public_key=bytes.fromhex(cred["public_key"]),
            credential_current_sign_count=cred["sign_count"])
    except Exception as e:  # noqa: BLE001
        logger.warning("login verify failed: %s", e)
        return web.json_response({"error": "verification failed"}, status=401)
    cred["sign_count"] = verification.new_sign_count
    _save_credential(cred)
    resp = web.json_response({"ok": True})
    resp.set_cookie(SESSION_COOKIE, _new_session(), max_age=_SESSION_TTL,
                     httponly=True, samesite="Strict", secure=_SECURE_COOKIE)
    return resp
