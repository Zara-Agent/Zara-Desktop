# `web_server.py`

*867 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
web_server.py — the orb's in-app web interface.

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
```

## What it uses

Other code this file pulls in:

`__future__`, `asyncio`, `concurrent.futures`, `json`, `logging`, `os`, `pathlib`, `secrets`, `threading`, `time`, `uuid`

## Settings it defines

`PORT`, `HOST`, `_TOKEN`, `_WEB_DIR`, `_DATA_DIR`, `_HIST_FILE`, `_HIST_MAX`, `_POOL`, `_LOCK`, `_STATE`, `_LAST_POLL`, `_PREV_CONFIRM`, `_WEB_ACTIVE_WINDOW`, `_MUTED`, `_WATCHER`, `_WATCHER_TRIED`, `_MEM_CACHE`, `_MEM_BUILD_LOCK`, `_CODE_CACHE`, `_CODE_BUILD_LOCK`

## Jobs (functions) it defines

- `_web_is_active()`
- `_publish(event: str, data)` — Push an event to every open SSE client.
- `_push_perms()`
- `_push_agent_status(agent_name: str, status: str)`
- `_load_history()`
- `_hist_add(role: str, text: str)`
- `_mark_poll()`
- `_set_state(state: str, activity: str | None=None)`
- `_notify(text: str, kind: str='info')`
- `_web_confirm(summary: str, detail: str)` — Cooperative broker confirm handler.
- `_install_broker_handler()`
- `_permissions_snapshot()`
- `_skills_snapshot()`
- `async _index(request)`
- `_snapshot_payload()` — State + permissions + notifications + skills.
- `_voice_status()` — What the Jarvis voice loop can do here: mic→text (stt) and text→her voice (tts), plus which engines/voice are active.
- `_speak(text: str)` — Say `text` in Zara's real voice, off-thread (best-effort).
- `set_watcher(w)` — Let the GTK orb share its watcher so we don't open a 2nd screen capture.
- `_get_watcher()` — The screen watcher, lazily started the first time it's needed (so the web UI can SEE the screen too).
- `_think(msg: str)` — Run one agentic turn (blocking — call inside the pool).
- `async _bootstrap(request)`
- `async _events(request)`
- `async _chat(request)`
- `async _listen(request)` — Record the mic and transcribe (vosk).
- `async _converse(request)` — One hands-free Jarvis turn: listen → think → speak.
- `async _permission(request)`
- `async _skill(request)`
- `async _pause(request)`
- `async _memory_graph(request)` — Obsidian-style node/edge graph of Zara's markdown memory.
- `async _code_graph(request)` — Knowledge graph of the codebase (Python AST).
- `async _code_node(request)` — Source/docstring behind a clicked code node.
- `async _memory_note(request)` — The markdown text behind a clicked graph node.
- `async _voice(request)` — GET → voice status + the full voice list.
- `async _stream(request)` — Server-Sent Events: one long-lived connection that PUSHES every state / notification / permission / voice change the instant it happens — no polling.
- `async _history(request)` — GET → the persisted transcript;
- `async _json(request)`
- `_make_app()`
- `start()` — Launch the web UI server in a daemon thread (own asyncio loop).
