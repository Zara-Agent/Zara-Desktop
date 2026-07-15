# `auth.py`

*190 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
auth.py — WebAuthn (passkey) login for the orb's web UI, for when it's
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
```

## What it uses

Other code this file pulls in:

`__future__`, `json`, `logging`, `os`, `pathlib`, `secrets`, `time`, `typing`, `webauthn`, `webauthn.helpers.structs`

## Settings it defines

`RP_ID`, `RP_NAME`, `ORIGIN`, `_SECURE_COOKIE`, `_DATA_DIR`, `_CRED_FILE`, `SESSION_COOKIE`, `_SESSION_TTL`

## Jobs (functions) it defines

- `_load_credential()`
- `_save_credential(cred: dict)`
- `has_credential()`
- `_new_session()`
- `is_valid_session(token: Optional[str])`
- `async register_begin(request)`
- `async register_complete(request)`
- `async login_begin(request)`
- `async login_complete(request)`
