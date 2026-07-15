# `tests/test_smoke.py`

*159 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
Smoke tests for the zara-desktop web UI + voice pipeline.

Fast and self-contained: no models, audio devices, network, or LLM. Run with
`python -m pytest tests/` or directly: `python tests/test_smoke.py`.
```

## What it uses

Other code this file pulls in:

`asyncio`, `os`, `sys`

## Jobs (functions) it defines

- `test_split_chunks()`
- `_run_capture(pcm: bytes, start_timeout=4.0, max_utter=15.0)`
- `_frames(rms, secs)`
- `test_stt_endpointing()`
- `test_history_roundtrip(tmp_path=None)`
- `async _auth_checks()`
- `test_token_auth()`
- `test_push_agent_status_publishes_sse_event(monkeypatch)`
- `async _session_gate_checks()`
- `test_session_gate_when_passkey_registered(tmp_path, monkeypatch)`
