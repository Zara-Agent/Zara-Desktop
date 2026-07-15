# `window_tools.py`

*264 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
window_tools.py — window management for the orb on GNOME Wayland.

Wayland sandboxes apps from controlling each other's windows, so the classic
X11 tools (wmctrl/xdotool) don't work. On GNOME the supported path is a Shell
extension that exposes window operations over D-Bus. We talk to the
**"Window Calls"** extension (or its "Window Calls Extended" fork):

    bus name : org.gnome.Shell
    object   : /org/gnome/Shell/Extensions/Windows
    interface: org.gnome.Shell.Extensions.Windows
    methods  : List, GetTitle, Activate, Close, Move, Resize, MoveResize,
               Maximize, Minimize, Unmaximize, Details, ...

Install once (then log out/in or toggle it on):
    https://extensions.gnome.org/extension/4724/window-calls/
    (or "Window Calls Extended": .../5215/)

Every op routes through security.broker.BROKER (classify_window): listing is
tier-0 (instant), control ops confirm, close confirms. We never bypass the gate.
```

## What it uses

Other code this file pulls in:

`__future__`, `json`, `logging`, `re`, `security.broker`, `subprocess`, `typing`

## Settings it defines

`_DEST`, `_PATH`, `_IFACE`, `_TIMEOUT`, `_INSTALL_HINT`, `_ESC`, `_ALIASES`, `TOOLS`

## Jobs (functions) it defines

- `_denied(decision)`
- `_gdbus(method: str, *args)` — Call one extension method via gdbus.
- `_payload_str(stdout: str)` — gdbus prints a single-element tuple like ('<text>',) — pull the text.
- `_list_raw()`
- `_title(win_id)`
- `_find(query: str)` — Resolve a free-text query to a single window id.
- `list_windows()`
- `_resolve_target(query, win_id)` — Prefer an explicit window id (needed to target one of SEVERAL windows of the same app, e.g.
- `_act(op: str, method: str, *extra, query=None, win_id=None)`
- `focus_window(query=None, win_id=None)`
- `close_window(query=None, win_id=None)`
- `maximize_window(query=None, win_id=None)`
- `minimize_window(query=None, win_id=None)`
- `_frame(wid)`
- `_act_geom(op: str, x, y, w, h, query=None, win_id=None)` — Position/size a window via the ATOMIC MoveResize, filling any unspecified dimension from its current frame.
- `move_window(query=None, x: int=0, y: int=0, win_id=None)`
- `resize_window(query=None, width: int=0, height: int=0, win_id=None)`
- `move_resize_window(query=None, x: int=0, y: int=0, width: int=0, height: int=0, win_id=None)` — Position AND size in one atomic op
