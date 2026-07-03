"""web_server.py — the orb's in-app web interface.

Serves zara-desktop/web/index.html (big centre orb, permissions + notifications
on the left, skills on the right) and bridges it to the SAME live internals the
GTK orb uses:

  - chat        -> agent.act           (her real agentic brain + memory)
  - skills      -> gateway registry    (live tools; custom ones flagged)
  - permissions -> security.broker     (Tier-1 confirms surface here, with a
                   web confirm handler that blocks the action until you answer)
  - notifications <- sub-agent + quarantine deliveries

Every wiring point is best-effort: if a dependency is missing the endpoint
degrades gracefully and the front-end falls back to its built-in demo data, so
the page is always interactive.

  GET  /                     -> the UI
  GET  /api/bootstrap        -> {state, permissions, notifications, skills, voice}
  GET  /api/events           -> same snapshot  (legacy poll; fallback only)
  GET  /api/stream           -> Server-Sent Events: snapshot then live deltas
                                (state / notifs / perms / voice / skills)
  GET  /api/history          -> {messages}  (persisted transcript)
  DELETE /api/history        -> clear the transcript
  POST /api/chat   {message} -> {reply}
  POST /api/permission {id, decision: allow|deny|always}
  POST /api/skill  {name, action: approve|reject}
  POST /api/pause  {paused}

Run standalone:   python web_server.py     (then open http://localhost:8079)
Or from main.py:  import web_server; web_server.start()
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

logger = logging.getLogger("zara-orb.web")

PORT = int(os.environ.get("ORB_WEB_PORT", "8079"))
# Bind to loopback only — the orb window loads http://localhost, so there is no
# reason to expose her agent (which can run shell commands) to the LAN. Override
# with ORB_WEB_HOST=0.0.0.0 only if you deliberately want remote access.
HOST = os.environ.get("ORB_WEB_HOST", "127.0.0.1")
# Per-launch token: mutating requests (POST/DELETE) must carry it in the
# X-Zara-Token header. The served page is templated with it, so the local UI
# has it; a malicious web page you visit cannot read it (cross-origin) and so
# cannot drive her actions via your browser. Reads stay open (loopback only).
_TOKEN = secrets.token_urlsafe(18)
_WEB_DIR = Path(__file__).resolve().parent / "web"

# Persisted chat transcript: survives window reloads/restarts so the thread is
# never lost. Lives next to the orb's data dir (~/.zara-orb) — NOT the agent's
# cross-device memory (that's separate; this is just the on-screen transcript).
_DATA_DIR = Path(os.environ.get("AGENT_DATA_DIR", str(Path.home() / ".zara-orb" / "agent_data")))
_HIST_FILE = _DATA_DIR.parent / "orb_chat.json"
_HIST_MAX = 300

# A dedicated pool for blocking work (agent.act). The loop's *default* executor
# is unreliable on a manually-created loop run via run_forever in a daemon
# thread, so we always hand blocking calls to this explicit pool.
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="zara-web")

# ── shared, thread-safe state the HTTP loop reads and other threads write ────
_LOCK = threading.Lock()
_STATE = {"state": "idle", "activity": "resting — tap to talk"}
_NOTIFS: list[dict] = []   # real events only (skill quarantines, sub-agent results)
_PENDING: dict[str, dict] = {}   # id -> {id, summary, reason, tier, _event, _box}
_LAST_POLL = 0.0                 # monotonic time the web UI last polled
_PREV_CONFIRM = None             # the handler we displaced (e.g. the GTK dialog)
_WEB_ACTIVE_WINDOW = 6.0         # a client polling within this many seconds = "open"

# ── live push (SSE) ──────────────────────────────────────────────────────────
# Subscriber queues fed by _publish(); each open /api/stream connection drains
# one. _LOOP is the server's event loop, captured in run() so worker threads can
# schedule sends onto it thread-safely.
_LOOP: "asyncio.AbstractEventLoop | None" = None
_SSE_SUBS: "set[asyncio.Queue]" = set()

# ── persisted chat transcript ────────────────────────────────────────────────
_HISTORY: list[dict] = []


def _web_is_active() -> bool:
    # An open SSE connection means the page is up; fall back to the poll
    # timestamp for clients on the polling path.
    return bool(_SSE_SUBS) or (time.monotonic() - _LAST_POLL) < _WEB_ACTIVE_WINDOW


def _publish(event: str, data) -> None:
    """Push an event to every open SSE client. Thread-safe: schedules the
    enqueue onto the server loop, so it's callable from any worker thread."""
    loop = _LOOP
    if loop is None or not _SSE_SUBS:
        return

    def _fan_out():
        dead = []
        for q in _SSE_SUBS:
            try:
                q.put_nowait((event, data))
            except Exception:  # noqa: BLE001  (full/closed queue → drop the laggard)
                dead.append(q)
        for q in dead:
            _SSE_SUBS.discard(q)

    try:
        loop.call_soon_threadsafe(_fan_out)
    except Exception:  # noqa: BLE001
        pass


def _push_perms() -> None:
    _publish("perms", _permissions_snapshot())


def _push_agent_status(agent_name: str, status: str) -> None:
    _publish("agent_status", {"agent": agent_name, "status": status})


def _load_history() -> None:
    global _HISTORY
    try:
        if _HIST_FILE.exists():
            _HISTORY = json.loads(_HIST_FILE.read_text("utf-8"))[-_HIST_MAX:]
    except Exception as e:  # noqa: BLE001
        logger.info("chat history load skipped: %s", e)
        _HISTORY = []


def _hist_add(role: str, text: str) -> None:
    if not text:
        return
    with _LOCK:
        _HISTORY.append({"role": role, "text": text, "when": time.strftime("%H:%M")})
        del _HISTORY[:-_HIST_MAX]
        snapshot = list(_HISTORY)
    try:
        _HIST_FILE.parent.mkdir(parents=True, exist_ok=True)
        _HIST_FILE.write_text(json.dumps(snapshot, ensure_ascii=False), "utf-8")
    except Exception as e:  # noqa: BLE001
        logger.info("chat history save skipped: %s", e)


def _mark_poll() -> None:
    global _LAST_POLL
    _LAST_POLL = time.monotonic()


def _set_state(state: str, activity: str | None = None) -> None:
    with _LOCK:
        _STATE["state"] = state
        if activity is not None:
            _STATE["activity"] = activity
        snap = {"state": _STATE["state"], "activity": _STATE["activity"]}
    _publish("state", snap)   # live: drives the orb + the "thinking out loud" line


def _notify(text: str, kind: str = "info") -> None:
    with _LOCK:
        _NOTIFS.insert(0, {"kind": kind, "html": text, "when": time.strftime("%H:%M")})
        del _NOTIFS[40:]
        snap = list(_NOTIFS)
    _publish("notifs", snap)


# ── permissions: a broker confirm handler that asks through the web UI ───────
def _web_confirm(summary: str, detail: str) -> bool:
    """Cooperative broker confirm handler. If a web client is actively polling
    (the page is open) it asks there and blocks until answered (120s timeout →
    deny, fail-safe). If no web client is active, it delegates to whatever
    handler we displaced — typically the GTK orb's confirm dialog — so the
    desktop flow keeps working whether or not the web UI is open."""
    if not _web_is_active():
        if _PREV_CONFIRM is not None:
            return bool(_PREV_CONFIRM(summary, detail))
        return False
    pid = uuid.uuid4().hex[:8]
    ev = threading.Event()
    box = {"ok": False, "remember": False}
    tier = 2 if "DESTRUCTIVE" in detail else 1
    with _LOCK:
        _PENDING[pid] = {"id": pid, "summary": summary,
                         "reason": detail.split("] ")[-1] if "]" in detail else detail,
                         "tier": tier, "_event": ev, "_box": box}
    _push_perms()   # surface the request instantly (no poll wait)
    _set_state("listening", f"waiting for your OK: {summary[:60]}")
    ok = ev.wait(timeout=120)
    with _LOCK:
        _PENDING.pop(pid, None)
    _push_perms()   # clear it from the panel
    if not ok:
        return False
    if box["remember"]:
        try:
            from security.broker import BROKER
            BROKER.remember(summary)
        except Exception:  # noqa: BLE001
            pass
    return box["ok"]


def _install_broker_handler() -> None:
    global _PREV_CONFIRM
    try:
        from security.broker import BROKER
        # Keep whatever handler is already set (e.g. the GTK orb's dialog) so we
        # can delegate to it when no web client is open.
        _PREV_CONFIRM = getattr(BROKER, "_confirm", None)
        BROKER.set_confirm_handler(_web_confirm)
        logger.info("web confirm handler installed (delegates to %s when idle)",
                    "GTK dialog" if _PREV_CONFIRM else "deny")
    except Exception as e:  # noqa: BLE001
        logger.info("broker wiring skipped: %s", e)


def _permissions_snapshot() -> dict:
    paused = False
    allowed: list[str] = []
    try:
        from security.broker import BROKER
        paused = BROKER.paused
        allowed = list(getattr(BROKER, "_always", {}).keys())
    except Exception:  # noqa: BLE001
        pass
    with _LOCK:
        pending = [{"id": p["id"], "summary": p["summary"], "reason": p["reason"],
                    "tier": p["tier"]} for p in _PENDING.values()]
    return {"paused": paused, "pending": pending, "allowed": allowed}


# ── skills: list the live gateway registry, flag custom + quarantined ────────
def _skills_snapshot() -> list[dict] | None:
    try:
        import agent
        gw = getattr(getattr(agent, "_ACTOR", None), "_gw", None)
    except Exception:  # noqa: BLE001
        gw = None
    if gw is None:
        return None   # not ready -> front-end keeps its demo skills
    stored: dict = {}
    try:
        from tools.tool_engine import _load_stored
        stored = _load_stored() or {}
    except Exception:  # noqa: BLE001
        pass
    custom = set(stored.keys())
    out = []
    seen = set()
    try:
        for s in gw.registry.all():
            seen.add(s.name)
            out.append({
                "name": s.name,
                "desc": (s.description or "").strip(),
                "cat": getattr(s, "category", "general"),
                "tags": list(getattr(s, "tags", []) or [])[:3],
                "kind": "custom" if s.name in custom else "builtin",
                "status": "active",
            })
    except Exception as e:  # noqa: BLE001
        logger.debug("skills snapshot failed: %s", e)
        return None
    # self-built tools live in the tool-engine store (not gw.registry) — surface
    # them too, so a freshly built skill actually shows up in the panel.
    for name, meta in stored.items():
        if name in seen:
            continue
        desc = meta.get("description") if isinstance(meta, dict) else ""
        out.append({"name": name, "desc": (desc or "self-built tool").strip(),
                    "cat": "custom", "tags": ["built"], "kind": "custom", "status": "active"})
    out.sort(key=lambda x: (x["kind"] != "custom", x["name"]))
    return out


# ── HTTP handlers ────────────────────────────────────────────────────────────
async def _index(request):
    from aiohttp import web
    f = _WEB_DIR / "index.html"
    if not f.exists():
        return web.Response(status=404, text="web/index.html missing")
    # inject the per-launch token so the local UI can authenticate its writes
    html = f.read_text("utf-8").replace("__ZARA_TOKEN__", _TOKEN)
    return web.Response(text=html, content_type="text/html")


def _snapshot_payload():
    """State + permissions + notifications + skills. All helpers are cheap (no
    blocking I/O — the agent module is already imported and the gateway handle
    is just read), so this stays on the event loop.

    NOTE: `_permissions_snapshot()` takes `_LOCK` itself, and `_LOCK` is a plain
    (non-reentrant) Lock — so we must read state/notifs under the lock, RELEASE
    it, and only then call the sub-snapshots. Calling them while holding the
    lock self-deadlocks."""
    with _LOCK:
        payload = {"state": _STATE["state"], "activity": _STATE["activity"],
                   "notifications": list(_NOTIFS)}
    payload["permissions"] = _permissions_snapshot()
    payload["voice"] = _voice_status()
    sk = _skills_snapshot()
    if sk is not None:
        payload["skills"] = sk
    return payload


def _voice_status() -> dict:
    """What the Jarvis voice loop can do here: mic→text (stt) and text→her
    voice (tts), plus which engines/voice are active."""
    stt_ok, stt_eng = False, ""
    try:
        import stt
        stt_ok = bool(stt.available()[0])
        stt_eng = stt._engine() if stt_ok else ""
    except Exception:  # noqa: BLE001
        pass
    tts_ok, tts_eng, voice = False, "", ""
    try:
        import voice_out
        tts_ok = bool(voice_out.is_available())
        tts_eng = ("kokoro" if voice_out._has_kokoro()
                   else "edge-tts" if voice_out._has_edge() else "phone")
        voice = voice_out.get_voice()
    except Exception:  # noqa: BLE001
        pass
    return {"stt": stt_ok, "tts": tts_ok, "stt_engine": stt_eng,
            "tts_engine": tts_eng, "voice": voice, "muted": _MUTED}


_MUTED = False   # when True, replies are not spoken (toggled from the title bar)


def _speak(text: str) -> None:
    """Say `text` in Zara's real voice, off-thread (best-effort)."""
    if not text or _MUTED:
        return
    try:
        import voice_out
        voice_out.speak_async(text)
    except Exception as e:  # noqa: BLE001
        logger.info("tts skipped: %s", e)


_WATCHER = None          # screen-awareness; set by main.py or lazily created here
_WATCHER_TRIED = False


def set_watcher(w) -> None:
    """Let the GTK orb share its watcher so we don't open a 2nd screen capture."""
    global _WATCHER, _WATCHER_TRIED
    _WATCHER = w
    _WATCHER_TRIED = True


def _get_watcher():
    """The screen watcher, lazily started the first time it's needed (so the
    web UI can SEE the screen too). Best-effort: returns None if capture is
    unavailable (e.g. no portal/permission)."""
    global _WATCHER, _WATCHER_TRIED
    if _WATCHER is not None or _WATCHER_TRIED:
        return _WATCHER
    _WATCHER_TRIED = True
    try:
        import watcher as _w
        wt = _w.Watcher(interval=30)
        if wt.start():
            _WATCHER = wt
            logger.info("web UI screen awareness on")
        else:
            logger.info("web UI screen awareness unavailable (no capture)")
    except Exception as e:  # noqa: BLE001
        logger.info("watcher init skipped: %s", e)
    return _WATCHER


def _think(msg: str) -> str:
    """Run one agentic turn (blocking — call inside the pool). Feeds Zara a
    fresh description of what's on screen so she can actually analyse it."""
    screen_desc = None
    try:
        wt = _get_watcher()
        if wt is not None:
            screen_desc = wt.description_for_click()
    except Exception as e:  # noqa: BLE001
        logger.info("screen read skipped: %s", e)
    try:
        import agent
        return agent.act(msg, screen_desc=screen_desc,
                         on_progress=lambda t: _set_state("talking", t[:80]))
    except Exception as e:  # noqa: BLE001
        logger.warning("actor unavailable: %s", e)
        return f"my local brain isn't reachable right now ({e})."


async def _bootstrap(request):
    from aiohttp import web
    return web.json_response(_snapshot_payload())


async def _events(request):
    from aiohttp import web
    _mark_poll()   # the page is open + polling → route confirms to the web UI
    return web.json_response(_snapshot_payload())


async def _chat(request):
    from aiohttp import web
    data = await _json(request)
    msg = (data.get("message") or "").strip()
    if not msg:
        return web.json_response({"error": "empty"}, status=400)
    speak = bool(data.get("speak"))
    _hist_add("user", msg)
    _set_state("thinking", "thinking…")
    loop = asyncio.get_running_loop()
    reply = await loop.run_in_executor(_POOL, _think, msg)
    if speak:
        _speak(reply)
    _hist_add("zara", reply or "(no reply)")
    _set_state("idle", "resting — tap to talk")
    return web.json_response({"reply": reply or "(no reply)"})


async def _listen(request):
    """Record the mic and transcribe (vosk). Returns {status, text}."""
    from aiohttp import web
    data = await _json(request)
    seconds = int(data.get("seconds") or 6)
    _set_state("listening", "listening…")
    loop = asyncio.get_running_loop()

    def run():
        try:
            import stt
            return stt.listen(seconds)
        except Exception as e:  # noqa: BLE001
            return {"status": "error", "message": str(e)}

    res = await loop.run_in_executor(_POOL, run)
    _set_state("idle", "resting — tap to talk")
    return web.json_response(res)


async def _converse(request):
    """One hands-free Jarvis turn: listen → think → speak. Returns
    {heard, reply, status}. Drives the orb states the whole way through."""
    from aiohttp import web
    data = await _json(request)
    seconds = int(data.get("seconds") or 6)
    loop = asyncio.get_running_loop()

    def hear():
        try:
            import stt
            return stt.listen(seconds)
        except Exception as e:  # noqa: BLE001
            return {"status": "error", "message": str(e)}

    _set_state("listening", "listening…")
    res = await loop.run_in_executor(_POOL, hear)
    if res.get("status") != "ok" or not (res.get("text") or "").strip():
        _set_state("idle", "resting — tap to talk")
        return web.json_response({"status": "nospeech",
                                  "message": res.get("message") or "didn't catch that",
                                  "heard": ""})
    heard = res["text"].strip()
    _hist_add("user", heard)
    _set_state("thinking", f"heard: {heard[:60]}")
    reply = await loop.run_in_executor(_POOL, _think, heard)
    _speak(reply)
    _hist_add("zara", reply or "(no reply)")
    _set_state("idle", "resting — tap to talk")
    return web.json_response({"status": "ok", "heard": heard, "reply": reply})


async def _permission(request):
    from aiohttp import web
    data = await _json(request)
    pid = data.get("id")
    decision = (data.get("decision") or "").lower()
    with _LOCK:
        p = _PENDING.get(pid)
    if not p:
        return web.json_response({"ok": False, "error": "no such request"}, status=404)
    p["_box"]["ok"] = decision in ("allow", "always")
    p["_box"]["remember"] = decision == "always"
    p["_event"].set()
    _push_perms()
    return web.json_response({"ok": True})


async def _skill(request):
    from aiohttp import web
    data = await _json(request)
    name = (data.get("name") or "").strip()
    action = (data.get("action") or "").lower()
    ok = False
    try:
        import agent
        gw = getattr(getattr(agent, "_ACTOR", None), "_gw", None)
        if gw is not None:
            tool = "approve_skill" if action == "approve" else "reject_skill"
            sk = gw.registry.get(tool)
            if sk is not None:
                await sk.fn({"name": name})
                ok = True
    except Exception as e:  # noqa: BLE001
        logger.warning("skill action failed: %s", e)
    if ok:
        _notify(f"{action.title()}d skill <b>{name}</b>.", "skill")
    else:
        _notify(f"Couldn't {action} skill <b>{name}</b>.", "warn")
    return web.json_response({"ok": ok})


async def _pause(request):
    from aiohttp import web
    data = await _json(request)
    paused = bool(data.get("paused"))
    try:
        from security.broker import BROKER
        BROKER.pause() if paused else BROKER.resume()
    except Exception as e:  # noqa: BLE001
        logger.info("pause wiring skipped: %s", e)
    _set_state("paused" if paused else "idle",
               "paused — all actions frozen" if paused else "resting — tap to talk")
    _push_perms()
    return web.json_response({"ok": True, "paused": paused})


_MEM_CACHE = {"graph": None}
_MEM_BUILD_LOCK = threading.Lock()


async def _memory_graph(request):
    """Obsidian-style node/edge graph of Zara's markdown memory. Cached (it
    re-parses every note); ?refresh=1 rebuilds."""
    from aiohttp import web
    loop = asyncio.get_running_loop()
    if request.query.get("refresh"):
        _MEM_CACHE["graph"] = None

    def build():
        with _MEM_BUILD_LOCK:
            if _MEM_CACHE["graph"] is None:
                try:
                    import memory_graph
                    _MEM_CACHE["graph"] = memory_graph.build_graph()
                except Exception as e:  # noqa: BLE001
                    logger.warning("memory graph failed: %s", e)
                    return {"nodes": [], "edges": [], "groups": [], "error": str(e)}
        return _MEM_CACHE["graph"]

    return web.json_response(await loop.run_in_executor(_POOL, build))


_CODE_CACHE = {"graph": None}
_CODE_BUILD_LOCK = threading.Lock()


async def _code_graph(request):
    """Knowledge graph of the codebase (Python AST). Cached; ?refresh=1 rebuilds."""
    from aiohttp import web
    loop = asyncio.get_running_loop()
    if request.query.get("refresh"):
        _CODE_CACHE["graph"] = None

    def build():
        with _CODE_BUILD_LOCK:
            if _CODE_CACHE["graph"] is None:
                try:
                    import code_graph
                    _CODE_CACHE["graph"] = code_graph.build_graph()
                except Exception as e:  # noqa: BLE001
                    logger.warning("code graph failed: %s", e)
                    return {"nodes": [], "edges": [], "groups": [], "error": str(e)}
        return _CODE_CACHE["graph"]

    return web.json_response(await loop.run_in_executor(_POOL, build))


async def _code_node(request):
    """Source/docstring behind a clicked code node."""
    from aiohttp import web
    nid = request.query.get("id", "")
    loop = asyncio.get_running_loop()

    def fetch():
        try:
            import code_graph
            return code_graph.get_node(nid)
        except Exception as e:  # noqa: BLE001
            return {"label": "", "text": "", "error": str(e)}

    return web.json_response(await loop.run_in_executor(_POOL, fetch))


async def _memory_note(request):
    """The markdown text behind a clicked graph node."""
    from aiohttp import web
    nid = request.query.get("id", "")
    loop = asyncio.get_running_loop()

    def fetch():
        try:
            import memory_graph
            return memory_graph.get_note(nid)
        except Exception as e:  # noqa: BLE001
            return {"label": "", "text": "", "error": str(e)}

    return web.json_response(await loop.run_in_executor(_POOL, fetch))


async def _voice(request):
    """GET → voice status + the full voice list. POST {voice?, muted?} → set."""
    from aiohttp import web
    global _MUTED
    if request.method == "POST":
        data = await _json(request)
        if "muted" in data:
            _MUTED = bool(data["muted"])
        v = data.get("voice")
        if v:
            try:
                import voice_out
                voice_out.set_voice(v)
            except Exception as e:  # noqa: BLE001
                logger.info("set_voice failed: %s", e)
        _publish("voice", _voice_status())
    status = _voice_status()
    try:
        import voice_out
        status["voices"] = voice_out.list_voices()
    except Exception:  # noqa: BLE001
        status["voices"] = []
    return web.json_response(status)


async def _stream(request):
    """Server-Sent Events: one long-lived connection that PUSHES every state /
    notification / permission / voice change the instant it happens — no polling.
    Sends a full snapshot on connect, then deltas, with a heartbeat so proxies
    and the client's reconnect logic stay happy."""
    from aiohttp import web
    resp = web.StreamResponse(status=200, headers={
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",   # don't let any proxy buffer the stream
    })
    await resp.prepare(request)
    q: asyncio.Queue = asyncio.Queue(maxsize=256)
    _SSE_SUBS.add(q)

    async def send(event, data):
        await resp.write(f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n".encode())

    try:
        await send("snapshot", _snapshot_payload())
        while True:
            try:
                event, data = await asyncio.wait_for(q.get(), timeout=15)
            except asyncio.TimeoutError:
                await resp.write(b": ping\n\n")     # heartbeat
                continue
            await send(event, data)
    except (asyncio.CancelledError, ConnectionResetError):
        pass
    except Exception as e:  # noqa: BLE001
        logger.debug("sse connection closed: %s", e)
    finally:
        _SSE_SUBS.discard(q)
    return resp


async def _history(request):
    """GET → the persisted transcript; DELETE → clear it."""
    from aiohttp import web
    global _HISTORY
    if request.method == "DELETE":
        with _LOCK:
            _HISTORY = []
        try:
            _HIST_FILE.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass
        return web.json_response({"ok": True, "messages": []})
    with _LOCK:
        msgs = list(_HISTORY)
    return web.json_response({"messages": msgs})


async def _json(request) -> dict:
    try:
        return await request.json()
    except Exception:  # noqa: BLE001
        return {}


def _make_app():
    from aiohttp import web

    try:
        import auth as _auth_mod
    except Exception as e:  # noqa: BLE001
        logger.info("webauthn auth unavailable (%s) — token-only auth", e)
        _auth_mod = None

    @web.middleware
    async def _auth(request, handler):
        # Registration/login endpoints are always open (you need them to log
        # in in the first place).
        if request.path.startswith("/api/auth/"):
            return await handler(request)
        session_ok = (_auth_mod is not None
                      and _auth_mod.is_valid_session(request.cookies.get(_auth_mod.SESSION_COOKIE)))
        # Mutating calls must carry the per-launch token OR a valid session.
        if request.method in ("POST", "DELETE") and request.path.startswith("/api/"):
            if request.headers.get("X-Zara-Token") != _TOKEN and not session_ok:
                return web.json_response({"error": "forbidden"}, status=403)
        # Reads (GET, incl. SSE) stay open UNLESS a passkey has been
        # registered — at that point the app is assumed to be reachable
        # beyond loopback, so reads need a session too.
        elif (request.path.startswith("/api/") and _auth_mod is not None
              and _auth_mod.has_credential() and not session_ok):
            return web.json_response({"error": "forbidden"}, status=403)
        return await handler(request)

    @web.middleware
    async def _no_cache(request, handler):
        resp = await handler(request)
        # never let WebKit/browsers serve a stale index.html / effects.js / css
        try:
            if not getattr(resp, "prepared", False):
                resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
                resp.headers["Pragma"] = "no-cache"
        except Exception:  # noqa: BLE001
            pass
        return resp

    app = web.Application(middlewares=[_auth, _no_cache])
    app.router.add_get("/", _index)
    app.router.add_get("/api/bootstrap", _bootstrap)
    app.router.add_get("/api/events", _events)
    app.router.add_get("/api/stream", _stream)
    app.router.add_get("/api/history", _history)
    app.router.add_delete("/api/history", _history)
    app.router.add_post("/api/chat", _chat)
    app.router.add_post("/api/listen", _listen)
    app.router.add_post("/api/converse", _converse)
    app.router.add_post("/api/permission", _permission)
    app.router.add_post("/api/skill", _skill)
    app.router.add_post("/api/pause", _pause)
    app.router.add_get("/api/memory/graph", _memory_graph)
    app.router.add_get("/api/memory/note", _memory_note)
    app.router.add_get("/api/code/graph", _code_graph)
    app.router.add_get("/api/code/node", _code_node)
    app.router.add_get("/api/voice", _voice)
    app.router.add_post("/api/voice", _voice)
    if _auth_mod is not None:
        app.router.add_post("/api/auth/register/begin", _auth_mod.register_begin)
        app.router.add_post("/api/auth/register/complete", _auth_mod.register_complete)
        app.router.add_post("/api/auth/login/begin", _auth_mod.login_begin)
        app.router.add_post("/api/auth/login/complete", _auth_mod.login_complete)
    app.router.add_static("/web/", path=str(_WEB_DIR), show_index=False)
    return app


def start() -> None:
    """Launch the web UI server in a daemon thread (own asyncio loop)."""
    # surface sub-agent deliveries as notifications too (best-effort)
    try:
        import agent
        agent.set_delivery_callback(lambda text: _notify(text, "agent"))
    except Exception as e:  # noqa: BLE001
        logger.info("agent delivery wiring skipped: %s", e)
    try:
        from agents.subagent_base import add_status_listener
        add_status_listener(_push_agent_status)
    except Exception as e:  # noqa: BLE001
        logger.info("agent status wiring skipped: %s", e)
    _install_broker_handler()

    # See the screen on its own from launch (start the watcher now, off-thread
    # so the one-time portal grant / token-restore happens at startup), and warm
    # the gateway so real skills populate without needing a first chat.
    _load_history()

    def _warmup():
        try:
            _get_watcher()
        except Exception as e:  # noqa: BLE001
            logger.info("watcher warmup skipped: %s", e)
        try:
            import stt           # preload the STT model so the first mic turn is fast
            stt.warm()
        except Exception as e:  # noqa: BLE001
            logger.info("stt warm skipped: %s", e)
        try:
            import voice_out     # preload the TTS (kokoro) model so the first reply is fast
            voice_out.warm()
        except Exception as e:  # noqa: BLE001
            logger.info("tts warm skipped: %s", e)
        try:
            import agent
            agent.warm()
        except Exception as e:  # noqa: BLE001
            logger.info("gateway warm skipped: %s", e)
        try:
            # Pre-load the LOCAL chat model into (V)RAM with a 1-token throwaway
            # gen so the FIRST real message isn't the one paying the load cost.
            # Skipped silently for cloud models (the warm is cheap/harmless there).
            import requests as _rq
            from core.config import OLLAMA_URL, MODEL, OLLAMA_KEEP_ALIVE
            _rq.post(OLLAMA_URL, timeout=90, json={
                "model": MODEL, "stream": False, "keep_alive": OLLAMA_KEEP_ALIVE,
                "messages": [{"role": "user", "content": "hi"}],
                "options": {"num_predict": 1}})
            logger.info("model warm: %s preloaded", MODEL)
        except Exception as e:  # noqa: BLE001
            logger.info("model warm skipped: %s", e)
        # gateway is up now → push the real skills/state to any open SSE client
        # (the page that connected before warmup finished started on demo data).
        _publish("snapshot", _snapshot_payload())
    threading.Thread(target=_warmup, daemon=True).start()

    def run():
        global _LOOP
        try:
            from aiohttp import web
        except Exception as e:  # noqa: BLE001
            logger.warning("aiohttp missing — web UI disabled (%s)", e)
            return
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        _LOOP = loop   # worker threads schedule SSE sends onto this loop
        runner = web.AppRunner(_make_app())
        loop.run_until_complete(runner.setup())
        site = web.TCPSite(runner, HOST, PORT)
        try:
            loop.run_until_complete(site.start())
        except Exception as e:  # noqa: BLE001
            logger.warning("web UI couldn't bind :%d (%s)", PORT, e)
            return
        logger.info("Zara web UI on http://localhost:%d", PORT)
        loop.run_forever()

    threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    start()
    print(f"Zara web interface → http://localhost:{PORT}  (Ctrl-C to stop)")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
