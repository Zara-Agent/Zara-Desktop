# `main.py`

*311 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
main.py — Zara Desktop Orb entrypoint (integrated).

Wires the pieces:
  - watcher  : always-on screen awareness (periodic capture + vision cache)
  - brain    : screen-aware, in-persona reply via Zara's real brain + memory
  - voice_out: speaks the reply (edge-tts), alongside the speech bubble
  - broker   : the permission gate for any computer action (confirm dialog here)
  - orb/pet_window/bubble: the floating animated UI

Flow: left-click -> "listening" -> (worker thread) grab cached screen desc +
brain.ask -> back on the GTK thread show bubble + speak + "talking" -> idle.
Right-click -> Pause freezes the watcher AND the broker (privacy / panic).

Run via run.sh (sets GDK_BACKEND=x11, PYTHONPATH, and the desktop data dirs).
```

## What it uses

Other code this file pulls in:

`__future__`, `bubble`, `chat_panel`, `gi`, `gi.repository`, `logging`, `os`, `pet_window`, `security.broker`, `signal`, `sys`, `threading`

## Settings it defines

`ORB_SIZE`

## Things (classes) it defines

### `App`

What it can do:

- `__init__(self)`
- `on_click(self)`
- `on_chat_submit(self, text: str)` — A message arrived (typed or from voice).
- `on_mic(self)`
- `_listen(self)`
- `_on_heard(self, res: dict)`
- `_think(self, user_text: str='')`
- `_on_progress(self, text: str)` — Called from the actor's worker thread with each tool-progress string.
- `_show_progress(self, text: str)`
- `_respond(self, reply: str)`
- `_to_idle(self)`
- `_confirm_dialog(self, summary: str, detail: str)`
- `_on_agent_result(self, text: str)` — Called from the actor's worker thread when a delegated agent finishes.
- `_deliver_followup(self, text: str)`
- `_kickoff_daily_summary(self)`
- `_tick_daily_summary(self)`
- `on_toggle_pause(self, paused: bool)`
- `on_quit(self)`
- `run(self)`

## Jobs (functions) it defines

- `main()`
