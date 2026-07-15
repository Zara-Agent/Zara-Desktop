# `screen.py`

*319 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
screen.py — full-screen capture for the orb (GNOME 49 / Wayland).

Findings on this box (GNOME Shell 49):
  - `org.gnome.Shell.Screenshot` -> AccessDenied (locked).
  - `org.gnome.Mutter.ScreenCast` (direct) -> "Session creation inhibited".
  - The **ScreenCast portal** is the supported path, but its GNOME impl is
    provided by `gnome-remote-desktop`, whose user service must be running
    (otherwise: "No such interface org.freedesktop.impl.portal.ScreenCast").

So we: ensure `gnome-remote-desktop.service` (user) is up, then drive the
ScreenCast portal. First grant shows ONE "Share your screen?" dialog; we
persist the restore-token (`~/.zara-orb/screencast.token`) so later runs are
silent. A PipeWire stream stays open; `grab()` pulls frames via GStreamer.

A CLI tool that captures unattended (grim/gnome-screenshot) is tried first.

Public API:
    cap = ScreenCapturer(); cap.start()   # prompts once, then silent
    img = cap.grab()                       # -> PIL.Image (RGB) or None
    cap.save(path) ; cap.stop()
    capture() / cleanup(path)              # one-shot convenience
```

## What it uses

Other code this file pulls in:

`__future__`, `logging`, `os`, `pathlib`, `shutil`, `subprocess`, `tempfile`, `typing`, `uuid`

## Settings it defines

`_TMPDIR`, `_TOKEN_FILE`, `_PORTAL`, `_PORTAL_PATH`, `_SC`

## Things (classes) it defines

### `ScreenCapturer`

What it can do:

- `__init__(self)`
- `_request_path(self, token: str)`
- `_portal_request(self, method: str, token: str, body, timeout_s: float)` — Subscribe to Response FIRST (avoids the emit-before-listen race), then issue the call, then run a short-lived main loop until reply.
- `_setup(self)`
- `_build_pipeline(self)`
- `start(self)`
- `grab(self)` — Latest frame as a PIL.Image (RGB), or None.
- `save(self, path: Optional[Path]=None)`
- `stop(self)`
- `_load_token(self)`
- `_save_token(self, tok: str)`

## Jobs (functions) it defines

- `_tmp_png()`
- `ensure_grd()` — Make sure gnome-remote-desktop (the ScreenCast portal impl) is running.
- `_cli_capture()`
- `_rowstride(min_bytes: int)` — GStreamer pads rows to a multiple of 4 bytes.
- `_get_capturer()`
- `capture()`
- `cleanup(path: Optional[Path])`
