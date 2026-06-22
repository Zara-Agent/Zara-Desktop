"""window_tools.py — window management for the orb on GNOME Wayland.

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
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
from typing import Optional

from security.broker import BROKER

logger = logging.getLogger("zara-orb.windows")

_DEST = "org.gnome.Shell"
_PATH = "/org/gnome/Shell/Extensions/Windows"
_IFACE = "org.gnome.Shell.Extensions.Windows"
_TIMEOUT = 10

_INSTALL_HINT = (
    "window control needs the 'Window Calls' GNOME extension — install it from "
    "https://extensions.gnome.org/extension/4724/window-calls/ and enable it, "
    "then try again.")


def _denied(decision) -> dict:
    return {"status": "denied", "tier": decision.tier, "reason": decision.reason,
            "summary": decision.summary}


def _gdbus(method: str, *args) -> tuple[bool, str]:
    """Call one extension method via gdbus. Returns (ok, payload_or_error).
    payload is the raw stdout (GVariant tuple text)."""
    argv = ["gdbus", "call", "--session", "--dest", _DEST,
            "--object-path", _PATH, "--method", f"{_IFACE}.{method}"]
    argv += [str(a) for a in args]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=_TIMEOUT)
    except FileNotFoundError:
        return False, "gdbus not found"
    except subprocess.TimeoutExpired:
        return False, f"gdbus timed out calling {method}"
    if p.returncode != 0:
        err = (p.stderr or "").strip()
        if "UnknownMethod" in err or "ServiceUnknown" in err or "UnknownObject" in err:
            return False, _INSTALL_HINT
        return False, err or f"{method} failed"
    return True, (p.stdout or "").strip()


_ESC = {"\\\\": "\\", "\\'": "'", '\\"': '"', "\\n": "\n", "\\t": "\t", "\\r": "\r"}


def _payload_str(stdout: str) -> str:
    """gdbus prints a single-element tuple like  ('<text>',)  — pull the text.

    Only un-escape gdbus's own escape sequences (\\\\ \\' \\" \\n \\t \\r) in a
    single pass. Do NOT use unicode_escape: gdbus emits real UTF-8 chars as raw
    bytes (text=True already decoded them), so unicode_escape would mangle every
    multibyte glyph (e.g. powerline/braille chars in a terminal title)."""
    s = stdout.strip()
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1].rstrip(",").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        s = s[1:-1]
    return re.sub(r"\\[\\'\"ntr]", lambda m: _ESC[m.group(0)], s)


def _list_raw() -> tuple[bool, object]:
    ok, out = _gdbus("List")
    if not ok:
        return False, out
    try:
        return True, json.loads(_payload_str(out))
    except Exception as e:  # noqa: BLE001
        return False, f"could not parse window list: {e}"


def _title(win_id) -> str:
    ok, out = _gdbus("GetTitle", win_id)
    return _payload_str(out) if ok else ""


# Generic word → real app/wm_class keywords, so "terminal" finds kitty, etc.
_ALIASES = {
    "terminal": ["kitty", "gnome-terminal", "konsole", "xterm", "alacritty",
                 "terminator", "tilix", "wezterm", "term"],
    "term": ["kitty", "gnome-terminal", "konsole", "xterm", "alacritty"],
    "browser": ["brave", "firefox", "chrome", "chromium", "edge", "vivaldi"],
    "files": ["nautilus", "files", "dolphin", "thunar", "nemo"],
    "explorer": ["nautilus", "files", "dolphin", "thunar", "nemo"],
    "editor": ["code", "gedit", "sublime", "kate", "nvim", "vim"],
    "vscode": ["code"], "vs code": ["code"],
    "calculator": ["calculator", "gnome-calculator", "kcalc"],
    "music": ["spotify", "rhythmbox", "audacious"],
}


def _find(query: str) -> tuple[Optional[int], str]:
    """Resolve a free-text query to a single window id. Returns (id, label) or
    (None, reason). Matches case-insensitively on wm_class or title (with
    common aliases like terminal→kitty); on a miss, the reason LISTS the open
    windows so the caller can retry with a real name. Prefers the focused one."""
    ok, wins = _list_raw()
    if not ok:
        return None, str(wins)
    q = (query or "").strip().lower()
    needles = [q] + _ALIASES.get(q, [])
    matches, avail = [], []
    for w in wins:
        wid = w.get("id")
        cls = (w.get("wm_class") or w.get("wm_class_instance") or "")
        title = _title(wid)
        hay = f"{cls} {title}".lower()
        avail.append(cls or title or "?")
        if not q or any(n and n in hay for n in needles):
            matches.append((wid, f"{cls or '?'} — {title or '(untitled)'}",
                            bool(w.get("focus"))))
    if not matches:
        return None, (f"no open window matches {query!r}. Open windows: "
                      f"{', '.join(sorted(set(avail)))} — retry with one of these.")
    matches.sort(key=lambda m: not m[2])  # focused first
    wid, label, _ = matches[0]
    if len(matches) > 1:
        label += f"  (+{len(matches) - 1} other match(es))"
    return wid, label


# ── public, broker-gated ops ─────────────────────────────────────────────────
def list_windows() -> dict:
    d = BROKER.classify_window("list", "all")
    if not BROKER.authorize(d):
        return _denied(d)
    ok, wins = _list_raw()
    if not ok:
        return {"status": "error", "message": str(wins)}
    out = []
    for w in wins:
        wid = w.get("id")
        out.append({"id": wid,
                    "app": w.get("wm_class") or w.get("wm_class_instance"),
                    "title": _title(wid),
                    "focused": bool(w.get("focus"))})
    return {"status": "ok", "windows": out}


def _resolve_target(query, win_id) -> tuple[Optional[int], str]:
    """Prefer an explicit window id (needed to target one of SEVERAL windows of
    the same app, e.g. two kitty terminals — names all match the same one).
    Fall back to a name/alias query via _find()."""
    if win_id not in (None, "", 0, "0"):
        try:
            wid = int(win_id)
        except (TypeError, ValueError):
            return None, f"bad window id {win_id!r}"
        ok, wins = _list_raw()
        if ok:
            for w in wins:
                if w.get("id") == wid:
                    return wid, f"{w.get('wm_class') or '?'} — {_title(wid) or '(untitled)'}"
        return wid, f"id {wid}"   # not in list, but trust the caller
    return _find(query)


def _act(op: str, method: str, *extra, query=None, win_id=None) -> dict:
    wid, label = _resolve_target(query, win_id)
    if wid is None:
        return {"status": "error", "message": label}
    d = BROKER.classify_window(op, label)
    if not BROKER.authorize(d):
        return _denied(d)
    ok, out = _gdbus(method, wid, *extra)
    if not ok:
        return {"status": "error", "message": out}
    return {"status": "ok", op: label, "id": wid}


def focus_window(query=None, win_id=None) -> dict:
    return _act("focus", "Activate", query=query, win_id=win_id)


def close_window(query=None, win_id=None) -> dict:
    return _act("close", "Close", query=query, win_id=win_id)


def maximize_window(query=None, win_id=None) -> dict:
    return _act("maximize", "Maximize", query=query, win_id=win_id)


def minimize_window(query=None, win_id=None) -> dict:
    return _act("minimize", "Minimize", query=query, win_id=win_id)


def _frame(wid) -> dict:
    ok, out = _gdbus("GetFrameRect", wid)
    if ok:
        try:
            return json.loads(_payload_str(out))
        except Exception:  # noqa: BLE001
            pass
    return {}


def _act_geom(op: str, x, y, w, h, query=None, win_id=None) -> dict:
    """Position/size a window via the ATOMIC MoveResize, filling any unspecified
    dimension from its current frame. Doing move and resize as one op stops
    GNOME re-centring the window on resize (which made side-by-side overlap)."""
    wid, label = _resolve_target(query, win_id)
    if wid is None:
        return {"status": "error", "message": label}
    d = BROKER.classify_window(op, label)
    if not BROKER.authorize(d):
        return _denied(d)
    cur = _frame(wid)
    fx = int(x) if x is not None else int(cur.get("x", 0))
    fy = int(y) if y is not None else int(cur.get("y", 0))
    fw = int(w) if w is not None else int(cur.get("width", 800))
    fh = int(h) if h is not None else int(cur.get("height", 600))
    ok, out = _gdbus("MoveResize", wid, fx, fy, fw, fh)
    if not ok:
        return {"status": "error", "message": out}
    return {"status": "ok", op: label, "id": wid,
            "rect": {"x": fx, "y": fy, "width": fw, "height": fh}}


def move_window(query=None, x: int = 0, y: int = 0, win_id=None) -> dict:
    return _act_geom("move", x, y, None, None, query=query, win_id=win_id)


def resize_window(query=None, width: int = 0, height: int = 0, win_id=None) -> dict:
    return _act_geom("resize", None, None, width, height, query=query, win_id=win_id)


def move_resize_window(query=None, x: int = 0, y: int = 0, width: int = 0,
                       height: int = 0, win_id=None) -> dict:
    """Position AND size in one atomic op — best for tiling/snapping."""
    return _act_geom("place", x, y, width, height, query=query, win_id=win_id)


TOOLS = {
    "list_windows": list_windows, "focus_window": focus_window,
    "close_window": close_window, "maximize_window": maximize_window,
    "minimize_window": minimize_window, "move_window": move_window,
    "resize_window": resize_window,
}
