"""Smoke tests for the zara-desktop web UI + voice pipeline.

Fast and self-contained: no models, audio devices, network, or LLM. Run with
`python -m pytest tests/` or directly: `python tests/test_smoke.py`.
"""
import os
import sys
import asyncio

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ── TTS: sentence chunking ────────────────────────────────────────────────────
def test_split_chunks():
    import voice_out as v
    t = ("Hey Owner. I opened two terminals and tiled them side by side. "
         "The left runs the build, the right tails logs. Want me to watch it?")
    chunks = v._split_chunks(t)
    assert len(chunks) >= 2, "a multi-sentence reply should split"
    assert all(len(c) <= 240 for c in chunks), "chunks respect the max length"
    assert v._split_chunks("Done.") == ["Done."], "short text = one chunk"
    assert v._split_chunks("   ") == [], "blank text = no chunks"


# ── STT: energy-VAD endpointing (synthetic audio over a real pipe) ────────────
def _run_capture(pcm: bytes, start_timeout=4.0, max_utter=15.0):
    import numpy as np  # noqa: F401  (stt needs it; skip cleanly if absent)
    import stt, threading

    class _Stdout:
        def __init__(self, fd): self._fd = fd
        def fileno(self): return self._fd

    class _Proc:
        def __init__(self, fd): self.stdout = _Stdout(fd)
        def terminate(self): pass
        def wait(self, timeout=None): pass
        def kill(self): pass

    r, w = os.pipe()
    threading.Thread(target=lambda: (os.write(w, pcm), os.close(w)), daemon=True).start()
    orig_which, orig_popen, orig_max = stt.shutil.which, stt.subprocess.Popen, stt._MAX_UTTER
    stt.shutil.which = lambda x: "/usr/bin/arecord"
    stt.subprocess.Popen = lambda *a, **k: _Proc(r)
    stt._MAX_UTTER = max_utter
    try:
        return stt._capture_utterance(start_timeout)
    finally:
        stt.shutil.which, stt.subprocess.Popen, stt._MAX_UTTER = orig_which, orig_popen, orig_max
        try: os.close(r)
        except OSError: pass


def _frames(rms, secs):
    import numpy as np
    n = int(secs / (1024 / 16000))
    amp = rms if rms > 0 else 40
    return b"".join((np.random.randn(1024) * amp).astype("int16").tobytes() for _ in range(n))


def test_stt_endpointing():
    try:
        import numpy  # noqa: F401
    except Exception:
        return  # numpy absent → live capture disabled by design; nothing to test
    # speech in the middle → stop ~0.7s after it ends (not the full stream)
    secs = len(_run_capture(_frames(0, .4) + _frames(3000, 1.0) + _frames(0, 1.5))) / 2 / 16000
    assert 1.4 <= secs <= 2.0, f"should endpoint shortly after speech, got {secs:.2f}s"
    # all silence → empty (no-speech)
    assert _run_capture(_frames(0, 3.0), start_timeout=1.0) == b""
    # talking immediately (no quiet calibration) must still be captured
    secs = len(_run_capture(_frames(3000, 1.0) + _frames(0, 1.5))) / 2 / 16000
    assert secs >= 1.4, f"immediate speech must not be missed, got {secs:.2f}s"
    # continuous speech respects the hard cap
    secs = len(_run_capture(_frames(3000, 5.0), max_utter=2.0)) / 2 / 16000
    assert secs <= 2.3, f"should respect max-utterance cap, got {secs:.2f}s"


# ── history persistence ───────────────────────────────────────────────────────
def test_history_roundtrip(tmp_path=None):
    import importlib
    import web_server as ws
    ws._HISTORY.clear()
    ws._hist_add("user", "hello")
    ws._hist_add("zara", "hi there")
    assert [m["text"] for m in ws._HISTORY] == ["hello", "hi there"]
    assert all("when" in m and "role" in m for m in ws._HISTORY)


# ── security: mutating endpoints require the token ────────────────────────────
async def _auth_checks():
    from aiohttp.test_utils import TestServer, TestClient
    import web_server as ws
    async with TestClient(TestServer(ws._make_app())) as cl:
        r = await cl.post("/api/pause", json={"paused": True})           # no token
        assert r.status == 403, "mutating call without token must be rejected"
        r = await cl.delete("/api/history")                              # no token
        assert r.status == 403, "DELETE without token must be rejected"
        r = await cl.post("/api/pause", json={"paused": False},
                          headers={"X-Zara-Token": ws._TOKEN})           # good token
        assert r.status == 200, "mutating call with token must pass"
        r = await cl.get("/api/history")                                 # open read
        assert r.status == 200, "reads stay open"


def test_token_auth():
    asyncio.run(_auth_checks())


# ── agent status → SSE event ───────────────────────────────────────────────
def test_push_agent_status_publishes_sse_event(monkeypatch):
    import web_server as ws
    calls = []
    monkeypatch.setattr(ws, "_publish", lambda event, data: calls.append((event, data)))
    ws._push_agent_status("coder", "thinking")
    assert calls == [("agent_status", {"agent": "coder", "status": "thinking"})]


# ── session gate: once a passkey exists, reads require a session too ────────
async def _session_gate_checks():
    from aiohttp.test_utils import TestServer, TestClient
    import web_server as ws
    import auth
    async with TestClient(TestServer(ws._make_app())) as cl:
        r = await cl.get("/api/history")  # a GET, normally open
        assert r.status == 403, "reads must require a session once a passkey is registered"
        token = auth._new_session()
        r = await cl.get("/api/history", cookies={"zara_session": token})
        assert r.status == 200, "a valid session cookie must be accepted"


def test_session_gate_when_passkey_registered(tmp_path, monkeypatch):
    # Must NOT write to auth.py's real default _CRED_FILE path
    # (~/.zara-orb/webauthn_credential.json) — on a machine where a real
    # passkey is already registered, this test would silently overwrite and
    # then delete it. Redirect to an isolated tmp_path, same pattern already
    # used by tests/test_auth.py's `_clean_auth_state` fixture.
    import auth
    monkeypatch.setattr(auth, "_CRED_FILE", tmp_path / "webauthn_credential.json")
    auth._save_credential({"credential_id": "01", "public_key": "02", "sign_count": 0})
    try:
        asyncio.run(_session_gate_checks())
    finally:
        auth._sessions.clear()


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed = 0
    for fn in fns:
        try:
            fn()
            print(f"PASS  {fn.__name__}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {fn.__name__}: {e!r}")
    print(f"\n{len(fns) - failed}/{len(fns)} passed")
    sys.exit(1 if failed else 0)
