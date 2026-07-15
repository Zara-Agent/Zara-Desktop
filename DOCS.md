# Zara Desktop (the orb)

The floating orb on Owner's laptop. Same Zara as Telegram and Discord — same memory, same personality — but on the desktop she can actually do things: open apps, click, type, take screenshots, control volume and brightness.

## How to read these docs

- This page is the map: what lives where, and which files matter most.
- Every file has its own page under `docs/`. Open the one you care about.
- Those pages are built straight from the code, so they can't go stale in silence — re-run `gen_docs.py` after a change and they update.

## The important bits

These are the busiest parts of the code — the pieces most other files depend on. If you're new here, start with these:

- `web_server.py`
- `App.run`
- `desktop_tools.py`
- `Broker.authorize`
- `window_tools.py`
- `App`
- `voice_out.py`
- `Broker`
- `agent.py`
- `screen_share.py`

## Every folder (49 files)

### (top level)

- [`.gitignore`](docs/.gitignore.md)
- [`README.md`](docs/README.md.md)
- [`_pi_replay.py`](docs/_pi_replay.py.md) — _pi_replay.py — Pi-side half of pi_sync.py.
- [`agent.py`](docs/agent.py.md) — agent.py — the orb's LOCAL agentic actor: lets Zara actually DO things on this laptop (run / read / write / launch / window-control), not just chat.
- [`auth.py`](docs/auth.py.md) — auth.py — WebAuthn (passkey) login for the orb's web UI, for when it's reachable beyond loopback (e.g.
- [`brain.py`](docs/brain.py.md) — brain.py — route a request through Zara's actual brain (persona + memory).
- [`bubble.py`](docs/bubble.py.md) — bubble.py — Zara's speech bubble.
- [`chat_input.py`](docs/chat_input.py.md) — chat_input.py — the little 'talk to Zara' text box.
- [`chat_panel.py`](docs/chat_panel.py.md) — chat_panel.py — a minimal chat overlay for the orb.
- [`code_graph.py`](docs/code_graph.py.md) — code_graph.py — Zara-native codebase knowledge graph (no third-party deps).
- [`daily_summary.py`](docs/daily_summary.py.md) — daily_summary.py — push a daily memory summary FROM THE DESKTOP too.
- [`desktop_tools.py`](docs/desktop_tools.py.md) — desktop_tools.py — the orb's computer-control tool-pack.
- [`input_tools.py`](docs/input_tools.py.md) — input_tools.py — real cursor + keyboard automation on Wayland, via ydotool.
- [`install-deps.sh`](docs/install-deps.sh.md)
- [`main.py`](docs/main.py.md) — main.py — Zara Desktop Orb entrypoint (integrated).
- [`memory_graph.py`](docs/memory_graph.py.md) — memory_graph.py — build an Obsidian-style graph of Zara's memory.
- [`orb.py`](docs/orb.py.md) — orb.py — a rotating 3D particle-sphere orb (Cairo), matching the mareen repo.
- [`orb_server.py`](docs/orb_server.py.md) — orb_server.py — LAN HTTP bridge between the phone's discord_bot and the orb.
- [`pet_window.py`](docs/pet_window.py.md) — pet_window.py — the floating orb window.
- [`pi_sync.py`](docs/pi_sync.py.md) — pi_sync.py — keep the desktop orb's brain in step with the Pi's Zara.
- [`requirements.txt`](docs/requirements.txt.md)
- [`run.sh`](docs/run.sh.md)
- [`screen.py`](docs/screen.py.md) — screen.py — full-screen capture for the orb (GNOME 49 / Wayland).
- [`screen_share.py`](docs/screen_share.py.md) — screen_share.py — serve the laptop screen INTO Discord #pc, as images.
- [`skill_engine.py`](docs/skill_engine.py.md) — skill_engine.py — the orb's self-evolving skill engine.
- [`stt.py`](docs/stt.py.md) — stt.py — offline voice input for the orb (vosk / faster-whisper + mic).
- [`vision.py`](docs/vision.py.md) — vision.py — turn a screen frame into a text description.
- [`voice_out.py`](docs/voice_out.py.md) — voice_out.py — speak Zara's replies aloud (edge-tts -> audio playback).
- [`watcher.py`](docs/watcher.py.md) — watcher.py — always-on screen awareness.
- [`web_server.py`](docs/web_server.py.md) — web_server.py — the orb's in-app web interface.
- [`window_tools.py`](docs/window_tools.py.md) — window_tools.py — window management for the orb on GNOME Wayland.

### `security/`

- [`security/__init__.py`](docs/security____init__.py.md) — Security layer for the Zara desktop orb (permission broker).
- [`security/broker.py`](docs/security__broker.py.md) — broker.py — the permission broker: "full access, with guardrails".

### `systemd/`

- [`systemd/ydotoold.service`](docs/systemd__ydotoold.service.md)
- [`systemd/zara-orb.service`](docs/systemd__zara-orb.service.md)

### `tests/`

- [`tests/conftest.py`](docs/tests__conftest.py.md) — Shared test fixtures for the zara-desktop suite.
- [`tests/test_agent_status_e2e.py`](docs/tests__test_agent_status_e2e.py.md) — End-to-end: every specialist agent's run_task must produce a thinking -> idle agent_status pair on web_server's SSE stream.
- [`tests/test_auth.py`](docs/tests__test_auth.py.md) — WebAuthn passkey registration/login: tests the endpoint wiring (request parsing, credential storage, session issuance), not the WebAuthn library's own crypto
- [`tests/test_smoke.py`](docs/tests__test_smoke.py.md) — Smoke tests for the zara-desktop web UI + voice pipeline.

### `web/`

- [`web/README.md`](docs/web__README.md.md)
- [`web/Zara.desktop`](docs/web__Zara.desktop.md)
- [`web/effects.css`](docs/web__effects.css.md)
- [`web/effects.js`](docs/web__effects.js.md)
- [`web/index.html`](docs/web__index.html.md)
- [`web/launch.py`](docs/web__launch.py.md) — launch.py — open the Zara web interface in a real window on this desktop.
- [`web/zara-favicon.png`](docs/web__zara-favicon.png.md)
- [`web/zara-logo.png`](docs/web__zara-logo.png.md)
- [`web/zara-web.sh`](docs/web__zara-web.sh.md)

### `web/vendor/`

- [`web/vendor/force-graph.min.js`](docs/web__vendor__force-graph.min.js.md)
