"""input_tools.py — real cursor + keyboard automation on Wayland, via ydotool.

Wayland blocks apps from sending input to OTHER apps, so xdotool/wtype can't
drive the desktop. ydotool injects at the kernel level through /dev/uinput, so
it works everywhere — but it needs:

    sudo apt install ydotool
    # let the daemon access uinput WITHOUT root each boot:
    sudo groupadd -f input && sudo usermod -aG input "$USER"
    echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | \
        sudo tee /etc/udev/rules.d/99-uinput.rules
    sudo udevadm control --reload-rules && sudo modprobe uinput
    # then run the daemon (a user service is ideal):
    ydotoold &
    # (log out/in once so the 'input' group membership applies)

Until that's set up, every call returns a clear "ydotool not ready" message
(never a fake success). Coordinates are absolute screen pixels.

All ops go through security.broker.BROKER (classify_input).
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess

from security.broker import BROKER

logger = logging.getLogger("zara-orb.input")

_TIMEOUT = 10
# Common key names → Linux evdev keycodes (for press_key).
_KEYS = {
    "enter": 28, "return": 28, "esc": 1, "escape": 1, "tab": 15, "space": 57,
    "backspace": 14, "delete": 111, "up": 103, "down": 108, "left": 105,
    "right": 106, "home": 102, "end": 107, "pageup": 104, "pagedown": 109,
    "super": 125, "win": 125, "f5": 63, "f11": 87,
}
# ydotool click button codes (down+up combined).
_BUTTONS = {"left": "0xC0", "right": "0xC1", "middle": "0xC2"}


def _denied(d) -> dict:
    return {"status": "denied", "tier": d.tier, "reason": d.reason, "summary": d.summary}


def _env() -> dict:
    """ydotool talks to ydotoold over a socket; default path if unset."""
    e = dict(os.environ)
    e.setdefault("YDOTOOL_SOCKET", f"/run/user/{os.getuid()}/.ydotool_socket")
    return e


def _ready() -> tuple[bool, str]:
    if not shutil.which("ydotool"):
        return False, ("ydotool isn't installed — run `sudo apt install ydotool`, "
                       "set up uinput access, and start `ydotoold` (see input_tools.py).")
    return True, ""


def _run(args: list[str]) -> dict:
    ok, why = _ready()
    if not ok:
        return {"status": "error", "message": why}
    try:
        p = subprocess.run(["ydotool", *args], capture_output=True, text=True,
                           timeout=_TIMEOUT, env=_env())
        if p.returncode != 0:
            err = (p.stderr or p.stdout or "").strip()
            if "socket" in err.lower() or "connect" in err.lower():
                err += " — is ydotoold running? (`ydotoold &`)"
            return {"status": "error", "message": err or "ydotool failed"}
        return {"status": "ok"}
    except FileNotFoundError:
        return {"status": "error", "message": "ydotool not found"}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


# ── public, broker-gated ─────────────────────────────────────────────────────
def move_cursor(x: int, y: int) -> dict:
    d = BROKER.classify_input("move", f"{x},{y}")
    if not BROKER.authorize(d):
        return _denied(d)
    r = _run(["mousemove", "--absolute", str(int(x)), str(int(y))])
    return {**r, "at": [int(x), int(y)]} if r["status"] == "ok" else r


def click(button: str = "left", x: int = None, y: int = None) -> dict:
    """Click at the current position, or move to (x,y) first if given."""
    d = BROKER.classify_input("click", button)
    if not BROKER.authorize(d):
        return _denied(d)
    if x is not None and y is not None:
        m = _run(["mousemove", "--absolute", str(int(x)), str(int(y))])
        if m["status"] != "ok":
            return m
    code = _BUTTONS.get((button or "left").lower(), "0xC0")
    return _run(["click", code])


def double_click(x: int = None, y: int = None) -> dict:
    d = BROKER.classify_input("double_click", "left")
    if not BROKER.authorize(d):
        return _denied(d)
    if x is not None and y is not None:
        m = _run(["mousemove", "--absolute", str(int(x)), str(int(y))])
        if m["status"] != "ok":
            return m
    return _run(["click", "0xC0", "0xC0"])


def type_text(text: str) -> dict:
    d = BROKER.classify_input("type", (text or "")[:40])
    if not BROKER.authorize(d):
        return _denied(d)
    return _run(["type", text or ""])


def press_key(key: str) -> dict:
    """Press a named key (enter, tab, esc, up/down, f11, …) or a combo like
    'super' to open Activities."""
    d = BROKER.classify_input("key", key)
    if not BROKER.authorize(d):
        return _denied(d)
    code = _KEYS.get((key or "").lower().strip())
    if code is None:
        return {"status": "error",
                "message": f"unknown key {key!r}. Known: {', '.join(sorted(_KEYS))}"}
    return _run(["key", f"{code}:1", f"{code}:0"])


def scroll(amount: int = -3) -> dict:
    """Scroll wheel: negative = down, positive = up (in notches)."""
    d = BROKER.classify_input("scroll", str(amount))
    if not BROKER.authorize(d):
        return _denied(d)
    return _run(["mousemove", "-w", "--", "0", str(int(amount))])


TOOLS = {
    "move_cursor": move_cursor, "click": click, "double_click": double_click,
    "type_text": type_text, "press_key": press_key, "scroll": scroll,
}
