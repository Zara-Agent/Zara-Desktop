# Zara Desktop

A personal, proactive AI companion for the Linux desktop. **Zara** lives on your
screen as a glowing particle-sphere orb, talks back in her own voice, watches the
screen when you want her to, and can actually *do* things on the machine — move
the cursor, manage windows, read what's on screen, run skills she writes for
herself. She shares one brain and memory with the phone-based Zara agent.

Two ways to run her:

- **Web UI** (default) — a WebKitGTK window with the orb in the centre,
  **Permissions + Notifications** on the left, **Skills** on the right, and
  **Memory** / **Code** knowledge-graph tabs. Voice in/out makes it feel like
  Jarvis: talk, she thinks, she answers aloud.
- **Legacy GTK orb** (`ZARA_UI=gtk`) — a frameless floating "pet" that sits on
  the desktop.

---

## Features

- 🟠 **Live orb** — animated canvas particle-sphere that reacts to her state
  (idle / listening / thinking / talking).
- ⚡ **Live push (SSE)** — the UI is pushed every state / notification /
  permission / skill change instantly over `GET /api/stream` (no polling). Her
  replies **typewriter** in and her live tool-progress ("reading config.py…")
  shows as she works — thinking out loud. Falls back to polling if SSE drops.
- 💬 **Persistent chat** — the transcript is saved to `~/.zara-orb/orb_chat.json`,
  so reloading the window keeps the thread (`GET`/`DELETE /api/history`).
- 🗣️ **Voice (Jarvis mode)** — push-to-talk or hands-free continuous loop.
  STT via faster-whisper → vosk; TTS via kokoro → edge-tts → phone.
- 🧠 **Shared brain & memory** — routes through the same persona + memory the
  phone agent uses (`brain.py`).
- 🖱️ **Desktop control** — cursor + keyboard automation (ydotool on Wayland),
  window management, screen capture, and on-screen vision.
- 🧩 **Self-evolving skills** — she can write and register new skills at runtime
  (`skill_engine.py`); a built-in tool-pack covers common desktop actions.
- 🔐 **Permission broker** — every action is tiered (auto / confirm / blocked)
  and surfaced in the UI before it runs (`security/`).
- 🕸️ **Knowledge graphs** — an Obsidian-style graph of her markdown memory
  (`memory_graph.py`) and a native `ast`-based map of this codebase
  (`code_graph.py`), both browsable in the app.
- 👁️ **Ambient awareness** — optional always-on screen watcher (`watcher.py`).
- 🖥️ **Discord bridge** — relay the laptop screen into a Discord channel
  (`screen_share.py`, `orb_server.py`).

---

## Quick start

```bash
# 1. install system + python deps (see install-deps.sh for the apt list)
./install-deps.sh

# 2. launch the web UI window
./run.sh
#   → opens the "Zara" window (WebKitGTK) and serves http://localhost:8079

# variants
ZARA_UI=gtk ./run.sh          # legacy floating GTK orb instead
python3 web/launch.py         # web UI window directly
python3 web_server.py         # serve only — open http://localhost:8079 in a browser
```

`run.sh` autodetects `DISPLAY` / `DBUS` / Wayland session env so it starts
reliably whether launched from a terminal, a GNOME shortcut, autostart, or
systemd.

### Desktop launcher & shortcut

```bash
cp web/Zara.desktop ~/.local/share/applications/    # app-menu entry + icon
```

For a GNOME custom keyboard shortcut, point the command at the **absolute path**
of `web/zara-web.sh` (shortcuts run with no shell, so `cd … &&` won't work).

---

## Requirements

- Linux with a graphical session (developed on **Ubuntu 25.10**, GNOME / Wayland
  + XWayland).
- Python 3 with system GTK bindings: `python3-gi`, `python3-gi-cairo`,
  `python3-cairo`, `gir1.2-webkit2-4.1`, GStreamer + PipeWire gir packages.
- Optional voice extras (pip): `faster-whisper`, `kokoro`, `soundfile`,
  `edge-tts`, `vosk`; a mic recorder (`pw-record` / `arecord`); `ydotool` +
  `ydotoold` for input automation.

See [`requirements.txt`](requirements.txt) and [`install-deps.sh`](install-deps.sh)
for the exact apt + pip lists.

> **Note:** the desktop app shares the brain/gateway of the main **Zara agent
> repo**. `run.sh` adds the parent directory to `PYTHONPATH`, so it expects the
> agent repo checked out alongside (providing `core`, `gateway`, `tools`, …).
> The web UI's chrome (orb, graphs, voice) runs standalone; full agentic replies
> need that brain available.

---

## Voice (Jarvis mode)

| | preferred | fallback |
|---|---|---|
| **STT** (`stt.py`) | faster-whisper | vosk |
| **TTS** (`voice_out.py`) | kokoro | edge-tts → phone |

```bash
pip install --user --break-system-packages faster-whisper kokoro soundfile
```

**Live, endpointed capture (STT).** `stt.py` streams the mic and **stops as soon
as you stop talking** (energy-based voice-activity detection) rather than
recording a fixed block — so a 2-second command transcribes in ~2s. It reads raw
PCM from `arecord` straight into the recognizer (no temp WAV) and the model is
**warmed at startup** so the first utterance isn't slow. With live capture, the
`seconds` arg is the *start* timeout (how long to wait for you to begin); once
you do, it records until you pause. Falls back to fixed-length WAV recording
(pw-record) if raw streaming isn't available.

**Streamed speech (TTS).** `voice_out.py` splits her reply into sentence chunks
and runs a producer/consumer pipeline — it synthesizes chunk *N+1* while chunk
*N* is already playing — so she **starts talking after the first sentence**
instead of waiting for the whole reply to synthesize. The kokoro model is warmed
at startup too. Works across all backends (kokoro → edge-tts → phone).

Env knobs: `STT_BACKEND=whisper|vosk|auto`, `WHISPER_MODEL=base`,
`STT_SILENCE_END=0.7` (pause that ends a turn, s), `STT_MAX_SECONDS=15` (hard
cap), `STT_VAD_FACTOR=2.6` (speech = factor × noise floor),
`KOKORO_VOICE=af_heart`, `KOKORO_LANG=a`. If nothing is installed the voice
buttons dim and typing still works.

- **🎙 push-to-talk** — one turn: listen → think → speak.
- **◎ hands-free** — continuous loop; just talk, she replies in her voice.

---

## Memory & Code tabs

- **Memory** — `memory_graph.py` parses her markdown memory (bootstrap notes +
  dated daily notes) into a force-directed graph of notes, `##` sections,
  `[[wikilinks]]`, and title cross-references. Browse the index, search, click a
  node to read the rendered note.
- **Code** — `code_graph.py` builds a knowledge graph of this repo with pure
  Python `ast` (no third-party deps): modules, classes, functions, and
  import / call / inherit edges, with per-package communities and "god-node"
  detection.

See [`web/README.md`](web/README.md) for the full web UI, API endpoints, and
configuration details.

---

## Repository layout

| Path | What it is |
|---|---|
| `run.sh` | entrypoint — web UI by default, `ZARA_UI=gtk` for the pet |
| `main.py` | GTK orb application (legacy floating pet) |
| `web/` | web interface — `index.html`, `effects.*`, `launch.py`, server assets |
| `web_server.py` | aiohttp server for the web UI (orb, graphs, voice, skills) |
| `brain.py` | route a request through Zara's persona + memory |
| `agent.py` | local agentic actor — lets her act on the desktop |
| `skill_engine.py` | self-evolving skill registry |
| `desktop_tools.py` · `input_tools.py` · `window_tools.py` | computer-control tool-packs |
| `screen.py` · `vision.py` · `watcher.py` | screen capture, image→text, ambient awareness |
| `screen_share.py` · `orb_server.py` | Discord screen relay + LAN bridge to the phone |
| `stt.py` · `voice_out.py` | speech-to-text and text-to-speech |
| `memory_graph.py` · `code_graph.py` | the Memory and Code knowledge graphs |
| `security/` | action broker + permission tiers |
| `systemd/` | `ydotoold` + `zara-orb` service units |
| `orb.py` · `pet_window.py` · `bubble.py` · `chat_*.py` | GTK orb widgets |

---

## Implementation notes

- **The web UI window runs `web_server` as a separate process.** The server warms
  up the full agent/LLM stack (which can pull in torch/CUDA); initialising that
  in the same process as WebKitGTK crashes the renderer. `web/launch.py` spawns
  the server as its own process and the window only talks HTTP to localhost.
- On nvidia + Wayland the window pins the **mesa/llvmpipe (software) GL** stack
  and disables WebGL/GPU acceleration to avoid driver crashes — the orb and
  graphs are all canvas-2D, so no GPU is needed.

---

*Part of the Zara project — a personal AI agent that also runs on Android
(Termux) and Discord, sharing the same memory and brain.*
