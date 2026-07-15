# `tests/test_auth.py`

*171 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
WebAuthn passkey registration/login: tests the endpoint wiring (request
parsing, credential storage, session issuance), not the WebAuthn library's
own crypto — that's the library's job and it's covered by its own test
suite. verify_registration_response / verify_authentication_response are
monkeypatched to return a stand-in verification result.
```

## What it uses

Other code this file pulls in:

`asyncio`, `json`, `pytest`, `types`

## Jobs (functions) it defines

- `_client(loop=None)`
- `_clean_auth_state(tmp_path, monkeypatch)`
- `async _register_begin_then_complete(fake_verification)`
- `test_register_begin_rejects_when_already_registered(monkeypatch)`
- `test_register_complete_stores_credential_and_sets_session()`
- `test_register_complete_rejects_bad_verification()`
- `_register_a_credential()`
- `test_login_begin_404_when_no_credential()`
- `test_login_begin_returns_options_for_stored_credential()`
- `test_login_complete_updates_sign_count_and_sets_session()`
- `test_login_complete_rejects_bad_verification()`
- `test_login_complete_400_when_no_pending_challenge()`
- `test_has_credential_fails_closed_on_corrupted_file()`
