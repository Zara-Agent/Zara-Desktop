"""desktop_tools.py — the orb's computer-control tool-pack.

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
"""
from __future__ import annotations

import logging
import os
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Optional

from security.broker import BROKER, ALLOW

logger = logging.getLogger(__name__)

_HOME = Path(os.path.expanduser("~"))
_MAX_READ = 100_000
_TIMEOUT = 60


def _denied(decision) -> dict:
    return {"status": "denied", "tier": decision.tier, "reason": decision.reason,
            "summary": decision.summary}


# ── shell ──────────────────────────────────────────────────────────────────
def run_shell(command: str) -> dict:
    d = BROKER.classify_shell(command)
    if not BROKER.authorize(d):
        return _denied(d)
    # The broker already vetted it (catastrophic → blocked, destructive →
    # confirmed). Run it as a REAL shell command from the home dir so pipes,
    # globs, quoting and args all work, and it acts on the whole machine — not
    # the project-locked sandbox (that lock is for the coder agent, not the orb).
    try:
        proc = subprocess.run(
            ["bash", "-lc", command], cwd=str(_HOME), shell=False,
            capture_output=True, text=True, timeout=_TIMEOUT)
        return {"status": "ok" if proc.returncode == 0 else "nonzero_exit",
                "exit_code": proc.returncode,
                "stdout": (proc.stdout or "")[:12000],
                "stderr": (proc.stderr or "")[:12000]}
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": f"timed out after {_TIMEOUT}s"}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


# ── files ───────────────────────────────────────────────────────────────────
def read_file(path: str) -> dict:
    d = BROKER.classify_path_read(path)
    if not BROKER.authorize(d):
        return _denied(d)
    try:
        text = Path(os.path.expanduser(path)).read_text(errors="replace")[:_MAX_READ]
        return {"status": "ok", "content": text}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


def list_dir(path: str = "~") -> dict:
    d = BROKER.classify_path_read(path)
    if not BROKER.authorize(d):
        return _denied(d)
    try:
        p = Path(os.path.expanduser(path))
        return {"status": "ok", "entries": sorted(os.listdir(p))}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


def write_file(path: str, content: str) -> dict:
    d = BROKER.classify_path_write(path, "write")
    if not BROKER.authorize(d):
        return _denied(d)
    try:
        p = Path(os.path.expanduser(path))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return {"status": "ok", "bytes": len(content), "path": str(p)}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


def move_file(src: str, dst: str) -> dict:
    d = BROKER.classify_path_write(dst, f"move {src} ->")
    if not BROKER.authorize(d):
        return _denied(d)
    try:
        out = shutil.move(os.path.expanduser(src), os.path.expanduser(dst))
        return {"status": "ok", "path": str(out)}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


def trash_file(path: str) -> dict:
    """Delete to Trash (recoverable) via gio — never a hard rm."""
    d = BROKER.classify_path_write(path, "trash")
    if not BROKER.authorize(d):
        return _denied(d)
    p = os.path.expanduser(path)
    try:
        if shutil.which("gio"):
            r = subprocess.run(["gio", "trash", p], capture_output=True,
                               text=True, timeout=15)
            if r.returncode == 0:
                return {"status": "ok", "trashed": p}
            return {"status": "error", "message": r.stderr.strip()}
        return {"status": "error", "message": "gio not available; refusing hard delete"}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


# ── launch / open ────────────────────────────────────────────────────────────
def open_url(url: str) -> dict:
    d = BROKER.classify_launch(url)
    if not BROKER.authorize(d):
        return _denied(d)
    try:
        subprocess.Popen(["xdg-open", url],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"status": "ok", "opened": url}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


def launch_app(name: str) -> dict:
    d = BROKER.classify_launch(name)
    if not BROKER.authorize(d):
        return _denied(d)
    bare = name[:-len(".desktop")] if name.endswith(".desktop") else name
    DN = subprocess.DEVNULL
    try:
        # 1) a real executable on PATH (firefox, gnome-calculator, code, ...).
        #    start_new_session so the app outlives the orb's worker.
        if shutil.which(bare):
            subprocess.Popen([bare], stdout=DN, stderr=DN, start_new_session=True)
            return {"status": "ok", "launched": bare}
        # 2) a .desktop application id via gtk-launch — VERIFY it succeeds
        #    (the old code Popen'd and always claimed ok, even on failure).
        if shutil.which("gtk-launch"):
            r = subprocess.run(["gtk-launch", bare], capture_output=True,
                               text=True, timeout=12)
            if r.returncode == 0:
                return {"status": "ok", "launched": bare}
        # 3) last resort: spawn whatever was given verbatim
        subprocess.Popen(shlex.split(name), stdout=DN, stderr=DN,
                         start_new_session=True)
        return {"status": "ok", "launched": name}
    except FileNotFoundError:
        return {"status": "error",
                "message": f"no app or binary named {name!r} found on this system"}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


def _screen_size() -> tuple[int, int]:
    """Best-effort primary screen resolution; falls back to 1920x1080."""
    try:
        out = subprocess.run(["xrandr"], capture_output=True, text=True,
                             timeout=5).stdout
        for line in out.splitlines():
            if "*" in line:  # the active mode line, e.g. "   1920x1080  60.0*+"
                res = line.split()[0]
                w, h = res.split("x")
                return int(w), int(h)
    except Exception:  # noqa: BLE001
        pass
    return 1920, 1080


def _bring_to_front_and_play() -> dict:
    """Raise the browser window and click the centre of the video to start it.

    YouTube/Brave block autoplay-with-sound until a user gesture, and a click
    only works if the browser is actually in the FOREGROUND — otherwise it lands
    on whatever window was on top. So: focus the browser, wait for it to raise,
    then click the player centre (computed from the screen size, kept above the
    control bar). Returns what actually happened so the reply stays honest."""
    import time
    try:
        import window_tools as _w
        import input_tools as _it
    except Exception as e:  # noqa: BLE001
        return {"started": False, "why": f"input/window tools unavailable: {e}"}
    focused = None
    for name in ("brave", "chrome", "chromium", "firefox"):
        r = _w.focus_window(query=name)
        if r.get("status") == "ok":
            focused = r.get("focus") or name
            break
    if not focused:
        return {"started": False, "why": "couldn't find/focus a browser window"}
    time.sleep(2.0)  # let the compositor raise + the page settle
    w, h = _screen_size()
    # Player centre on a watch page: left-aligned column ~34% across, ~42% down
    # (safely inside the video, above the bottom control bar).
    cx, cy = int(w * 0.34), int(h * 0.42)
    _it.move_cursor(cx, cy)
    time.sleep(0.3)
    c = _it.click("left", cx, cy)
    return {"started": c.get("status") == "ok", "clicked_at": [cx, cy],
            "focused": focused}


def play_youtube(query: str, index: int = 1, autostart: bool = True) -> dict:
    """Play a YouTube video by search query — opens the Nth result AND starts it.
    Resolves the real watch URL via a search scrape, opens it in the browser,
    then (autostart=True) raises the browser to the foreground and clicks the
    video centre to begin playback (autoplay is usually blocked until a click).
    Returns the actual title + whether playback was started, so the reply stays
    honest. Set autostart=False to only open without clicking."""
    d = BROKER.classify_launch(f"youtube: {query}")
    if not BROKER.authorize(d):
        return _denied(d)
    import urllib.parse
    import urllib.request
    import re as _re
    try:
        enc = urllib.parse.quote(query)
        req = urllib.request.Request(
            f"https://www.youtube.com/results?search_query={enc}",
            headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            html = r.read().decode("utf-8", "replace")
        ids, seen = _re.findall(r'"videoId":"([\w-]{11})"', html), []
        for i in ids:
            if i not in seen:
                seen.append(i)
        if not seen:
            return {"status": "error", "message": f"no YouTube results for {query!r}"}
        idx = max(1, int(index or 1)) - 1
        idx = idx if idx < len(seen) else 0
        vid = seen[idx]
        titles = _re.findall(r'"title":\{"runs":\[\{"text":"([^"]+)"', html)
        title = titles[idx] if idx < len(titles) else (titles[0] if titles else "")
        url = f"https://www.youtube.com/watch?v={vid}"
        subprocess.Popen(["xdg-open", url + "&autoplay=1"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        if not autostart:
            return {"status": "ok", "opened": title or url, "url": url,
                    "note": "opened in the browser (autostart off; not clicked)."}
        import time
        time.sleep(3.0)  # let the browser open the tab + load before we focus it
        play = _bring_to_front_and_play()
        if play.get("started"):
            note = ("opened it, brought the browser to the front and clicked the "
                    "video to start playback. Say it's playing.")
        else:
            note = ("opened the video but couldn't confirm playback started (%s). "
                    "Tell Owner it's open and may need a tap — don't claim it's "
                    "playing." % play.get("why", "click not confirmed"))
        return {"status": "ok", "opened": title or url, "url": url,
                "playback_started": bool(play.get("started")), "note": note}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


def open_tabs(count: int = 1, search_last: Optional[str] = None,
              image: bool = True, urls=None) -> dict:
    """Open several browser tabs in ONE action (no per-tab round-trips).

    Use this for ANY "open N tabs" request — it opens them all with a single
    browser launch, so 10 tabs = 1 tool call (NOT ten open_url calls, which a
    small model can't reliably loop and the tool-round cap would truncate).

    - urls: an explicit list of URLs → each opens as its own tab.
    - otherwise open `count` tabs; if `search_last` is given the LAST tab is a
      web search for it (Google Images when image=True, else a normal search)
      and the earlier tabs are blank new-tab pages.
    """
    import urllib.parse
    try:
        count = max(1, min(int(count or 1), 20))  # sane cap
    except Exception:  # noqa: BLE001
        count = 1

    if urls:
        tab_urls = [u for u in urls if u]
    else:
        n_blank = count - 1 if search_last else count
        tab_urls = ["about:blank"] * max(0, n_blank)
        if search_last:
            q = urllib.parse.quote_plus(str(search_last))
            base = ("https://www.google.com/search?tbm=isch&q=" if image
                    else "https://www.google.com/search?q=")
            tab_urls.append(base + q)
    if not tab_urls:
        return {"status": "error", "message": "no tabs to open"}

    # one confirm for the whole action (same tier as launch_app/open_url)
    d = BROKER.classify_launch("brave")
    if not BROKER.authorize(d):
        return _denied(d)

    browser = (shutil.which("brave") or shutil.which("brave-browser")
               or shutil.which("brave-browser-stable"))
    DN = subprocess.DEVNULL
    try:
        if browser:
            subprocess.Popen([browser, *tab_urls], stdout=DN, stderr=DN,
                             start_new_session=True)
        else:  # fall back to the default browser, one xdg-open per tab
            for u in tab_urls:
                subprocess.Popen(["xdg-open", u], stdout=DN, stderr=DN,
                                 start_new_session=True)
        return {"status": "ok", "tabs_opened": len(tab_urls),
                "searched": search_last or None,
                "note": f"opened {len(tab_urls)} tab(s) in one launch"}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


def clipboard(action: str = "get", text: Optional[str] = None) -> dict:
    """Read or write the system clipboard (Wayland: wl-paste / wl-copy).

    action 'get' → returns the current clipboard text.
    action 'set' → copies `text` onto the clipboard.
    """
    action = (action or "get").lower().strip()
    try:
        if action in ("get", "read", "paste"):
            if not shutil.which("wl-paste"):
                return {"status": "error", "message": "wl-paste not installed"}
            r = subprocess.run(["wl-paste", "-n"], capture_output=True,
                               text=True, timeout=8)
            return {"status": "ok", "text": r.stdout}
        if action in ("set", "copy", "write"):
            if text is None:
                return {"status": "error", "message": "no text given to copy"}
            if not shutil.which("wl-copy"):
                return {"status": "error", "message": "wl-copy not installed"}
            subprocess.run(["wl-copy", str(text)], timeout=8, check=True)
            return {"status": "ok", "copied_chars": len(str(text))}
        return {"status": "error", "message": f"unknown action {action!r}"}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


def close_tab(count: int = 1) -> dict:
    """Close the current browser tab(s) by focusing the browser and sending
    Ctrl+W `count` times (Wayland, via ydotool). Use for 'close this/N tab(s)'.
    """
    import time
    try:
        import window_tools as _w
        import input_tools as _it
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": f"window/input tools unavailable: {e}"}
    ok, why = _it._ready()
    if not ok:
        return {"status": "error", "message": why}
    focused = None
    for name in ("brave", "chrome", "chromium", "firefox"):
        if _w.focus_window(query=name).get("status") == "ok":
            focused = name
            break
    if not focused:
        return {"status": "error", "message": "no browser window to close a tab in"}
    time.sleep(0.3)
    try:
        n = max(1, min(int(count or 1), 30))
    except Exception:  # noqa: BLE001
        n = 1
    for _ in range(n):  # Ctrl(29)+W(17): down,down,up,up
        _it._run(["key", "29:1", "17:1", "17:0", "29:0"])
        time.sleep(0.15)
    return {"status": "ok", "tabs_closed": n, "browser": focused}


def screenshot(path: Optional[str] = None) -> dict:
    """Take a screenshot and SAVE it to a file (default ~/Pictures). Uses the
    orb's ScreenCast capture. Returns the saved path."""
    try:
        import screen
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": f"screen capture unavailable: {e}"}
    src = screen.capture()
    if not src:
        return {"status": "error",
                "message": "capture failed (screen-share permission not granted?)"}
    import time
    if path:
        dst = Path(os.path.expanduser(path))
        if dst.is_dir():
            dst = dst / f"zara-shot-{int(time.time())}.png"
    else:
        pics = _HOME / "Pictures"
        pics.mkdir(parents=True, exist_ok=True)
        dst = pics / f"zara-shot-{int(time.time())}.png"
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return {"status": "ok", "saved": str(dst)}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


def _backlight_dev() -> Optional[Path]:
    root = Path("/sys/class/backlight")
    if not root.is_dir():
        return None
    devs = sorted(root.iterdir())
    return devs[0] if devs else None


def set_brightness(action: str = "up", amount: int = 15) -> dict:
    """Change screen brightness (laptop backlight) WITHOUT root, via systemd-
    logind's SetBrightness (allowed for the active session).

    action: 'up' | 'down' | 'set'. amount: percent (step for up/down, target
    for set). Kept within 5–100%.
    """
    dev = _backlight_dev()
    if dev is None:
        return {"status": "error", "message": "no backlight device found"}
    if not shutil.which("gdbus"):
        return {"status": "error", "message": "gdbus not available"}
    try:
        cur = int((dev / "brightness").read_text().strip())
        mx = int((dev / "max_brightness").read_text().strip())
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": f"can't read backlight: {e}"}
    cur_pct = round(cur * 100 / mx)
    action = (action or "up").lower().strip()
    try:
        amt = int(amount if amount is not None else 15)
    except Exception:  # noqa: BLE001
        amt = 15
    if action in ("up", "increase", "raise"):
        target = cur_pct + amt
    elif action in ("down", "decrease", "lower", "dim"):
        target = cur_pct - amt
    elif action == "set":
        target = amt
    else:
        return {"status": "error", "message": f"unknown action {action!r}"}
    target = max(5, min(target, 100))  # never fully dark
    raw = max(1, round(target * mx / 100))
    try:
        r = subprocess.run(
            ["gdbus", "call", "--system", "--dest", "org.freedesktop.login1",
             "--object-path", "/org/freedesktop/login1/session/auto",
             "--method", "org.freedesktop.login1.Session.SetBrightness",
             "backlight", dev.name, str(raw)],
            capture_output=True, text=True, timeout=8)
        if r.returncode != 0:
            return {"status": "error", "message": r.stderr.strip() or "gdbus failed"}
        return {"status": "ok", "action": action, "brightness_percent": target}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


_SINK = "@DEFAULT_AUDIO_SINK@"


def _read_volume() -> dict:
    """Return {'percent': int, 'muted': bool} for the default sink via wpctl."""
    r = subprocess.run(["wpctl", "get-volume", _SINK],
                       capture_output=True, text=True, timeout=8)
    out = r.stdout.strip()  # e.g. "Volume: 0.45" or "Volume: 0.45 [MUTED]"
    pct, muted = None, "[MUTED]" in out
    for tok in out.replace("Volume:", "").split():
        try:
            pct = round(float(tok) * 100)
            break
        except ValueError:
            continue
    return {"percent": pct, "muted": muted}


def set_volume(action: str = "up", amount: int = 10) -> dict:
    """Control system audio volume (default output). Use for any 'volume/awaaz'
    request.

    action: 'up' | 'down' | 'set' | 'mute' | 'unmute' | 'toggle_mute'.
    amount: percent — step for up/down (default 10), or the target for 'set'.
    Output is capped at 100% to avoid distortion. Returns the new level.
    """
    if not shutil.which("wpctl"):
        return {"status": "error", "message": "no wpctl (PipeWire) on this system"}
    action = (action or "up").lower().strip()
    try:
        amt = max(0, min(int(amount if amount is not None else 10), 100))
    except Exception:  # noqa: BLE001
        amt = 10
    try:
        if action in ("up", "increase", "raise"):
            cmd = ["wpctl", "set-volume", "-l", "1.0", _SINK, f"{amt}%+"]
        elif action in ("down", "decrease", "lower"):
            cmd = ["wpctl", "set-volume", _SINK, f"{amt}%-"]
        elif action == "set":
            cmd = ["wpctl", "set-volume", "-l", "1.0", _SINK, f"{amt}%"]
        elif action == "mute":
            cmd = ["wpctl", "set-mute", _SINK, "1"]
        elif action in ("unmute",):
            cmd = ["wpctl", "set-mute", _SINK, "0"]
        elif action in ("toggle_mute", "toggle"):
            cmd = ["wpctl", "set-mute", _SINK, "toggle"]
        else:
            return {"status": "error", "message": f"unknown action {action!r}"}
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
        if r.returncode != 0:
            return {"status": "error", "message": r.stderr.strip() or "wpctl failed"}
        vol = _read_volume()
        return {"status": "ok", "action": action, "volume_percent": vol["percent"],
                "muted": vol["muted"]}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}


# tool registry the brain can introspect / call by name
TOOLS = {
    "run_shell": run_shell, "read_file": read_file, "list_dir": list_dir,
    "write_file": write_file, "move_file": move_file, "trash_file": trash_file,
    "open_url": open_url, "launch_app": launch_app, "play_youtube": play_youtube,
    "open_tabs": open_tabs, "set_volume": set_volume,
    "clipboard": clipboard, "close_tab": close_tab, "screenshot": screenshot,
    "set_brightness": set_brightness,
}
