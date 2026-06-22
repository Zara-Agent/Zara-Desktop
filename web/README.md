# Zara web interface

A browser/desktop UI for the orb. Big particle-sphere orb in the centre,
**Permissions + Notifications** on the left, **Skills** on the right, and a
**Memory** tab with an Obsidian-style vault graph. Voice in/out makes it work
like Jarvis: talk to her, she thinks and answers in her own voice.

## Run

```bash
cd zara-desktop
python3 web/launch.py            # opens the "Zara" window (WebKitGTK)
# or, served only — open http://localhost:8079 in any browser:
PYTHONPATH=.:.. python3 web_server.py
# or the whole orb (floating pet + web UI together):
./run.sh
```

The app icon + GNOME launcher: `web/Zara.desktop` (Icon = `web/zara-logo.png`).
Install it with `cp web/Zara.desktop ~/.local/share/applications/`. For a GNOME
custom keyboard shortcut, set the command to the **absolute path** of
`web/zara-web.sh` (shortcuts run with no shell, so `cd … &&` does not work).

## Voice (Jarvis mode)

- **🎙 push-to-talk** — one turn: listen → think → speak.
- **◎ hands-free** — continuous loop; just talk, she replies in her voice.

Backends, best first, with automatic fallback:

| | preferred | fallback |
|---|---|---|
| STT (`stt.py`) | **faster-whisper** | vosk |
| TTS (`voice_out.py`) | **kokoro** | edge-tts → phone TTS |

Enable the good ones (one-time):

```bash
pip install --user --break-system-packages faster-whisper kokoro soundfile
# whisper model auto-downloads on first use; size via WHISPER_MODEL (tiny/base/small)
```

Env knobs: `STT_BACKEND=whisper|vosk|auto`, `WHISPER_MODEL=base`,
`KOKORO_VOICE=af_heart`, `KOKORO_LANG=a`. A mic recorder (`pw-record` or
`arecord`) is required for input. If nothing is installed the voice buttons
dim and typing still works.

## Memory tab

`GET /api/memory/graph` parses her markdown memory (`memory/bootstrap/*.md` +
dated daily notes) into nodes (files + `##` sections) and edges (hierarchy,
`[[wikilinks]]`, and title cross-references). Drag nodes, scroll to zoom, hover
for details, search to highlight. Built by `memory_graph.py`.

## API

`GET /api/bootstrap` · `GET /api/events` (poll) · `POST /api/chat {message,speak}` ·
`POST /api/listen {seconds}` · `POST /api/converse {seconds}` ·
`POST /api/permission {id,decision}` · `POST /api/skill {name,action}` ·
`POST /api/pause {paused}` · `GET /api/memory/graph`

All wired to the same brain / broker / skill registry the GTK orb uses.
