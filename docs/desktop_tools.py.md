# `desktop_tools.py`

*537 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
desktop_tools.py — the orb's computer-control tool-pack.

Every function routes through the permission broker (security.broker.BROKER):
the broker decides allow / confirm / block per the Balanced tiers, audits it,
and only then does the work happen here. This module never bypasses the gate.

  run_shell(cmd)            shell commands (tier 0 safe-allowlist auto-runs;
                            broader commands confirm; destructive blocked)
  read_file / list_dir      reads (tier 0 within safe roots)
  write_file / move_file    writes (tier 1 confirm)
  trash_file                delete -> Trash via `gio trash` (recoverable!)
  launch_app / open_url     launch apps / open URLs (tier 1 confirm)

Each returns a dict {"status": ..., ...}. Top-level module (not under tools/)
so it doesn't shadow the repo's `tools` package on PYTHONPATH.
```

## What it uses

Other code this file pulls in:

`__future__`, `logging`, `os`, `pathlib`, `security.broker`, `shlex`, `shutil`, `subprocess`, `typing`

## Settings it defines

`_HOME`, `_MAX_READ`, `_TIMEOUT`, `_SINK`, `TOOLS`

## Jobs (functions) it defines

- `_denied(decision)`
- `run_shell(command: str)`
- `read_file(path: str)`
- `list_dir(path: str='~')`
- `write_file(path: str, content: str)`
- `move_file(src: str, dst: str)`
- `trash_file(path: str)` — Delete to Trash (recoverable) via gio
- `open_url(url: str)`
- `launch_app(name: str)`
- `_screen_size()` — Best-effort primary screen resolution;
- `_bring_to_front_and_play()` — Raise the browser window and click the centre of the video to start it.
- `play_youtube(query: str, index: int=1, autostart: bool=True)` — Play a YouTube video by search query — opens the Nth result AND starts it.
- `open_tabs(count: int=1, search_last: Optional[str]=None, image: bool=True, urls=None)` — Open several browser tabs in ONE action (no per-tab round-trips).
- `clipboard(action: str='get', text: Optional[str]=None)` — Read or write the system clipboard (Wayland: wl-paste / wl-copy).
- `close_tab(count: int=1)` — Close the current browser tab(s) by focusing the browser and sending Ctrl+W `count` times (Wayland, via ydotool).
- `screenshot(path: Optional[str]=None)` — Take a screenshot and SAVE it to a file (default ~/Pictures).
- `_backlight_dev()`
- `set_brightness(action: str='up', amount: int=15)` — Change screen brightness (laptop backlight) WITHOUT root, via systemd- logind's SetBrightness (allowed for the active session).
- `_read_volume()` — Return {'percent': int, 'muted': bool} for the default sink via wpctl.
- `set_volume(action: str='up', amount: int=10)` — Control system audio volume (default output).
