"""screen.py — full-screen capture for the orb (GNOME 49 / Wayland).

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
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_TMPDIR = Path(tempfile.gettempdir()) / "zara-orb-shots"
_TMPDIR.mkdir(parents=True, exist_ok=True)
_TOKEN_FILE = Path(os.path.expanduser("~/.zara-orb/screencast.token"))

_PORTAL = "org.freedesktop.portal.Desktop"
_PORTAL_PATH = "/org/freedesktop/portal/desktop"
_SC = "org.freedesktop.portal.ScreenCast"


def _tmp_png() -> Path:
    return _TMPDIR / f"shot-{uuid.uuid4().hex}.png"


def ensure_grd() -> bool:
    """Make sure gnome-remote-desktop (the ScreenCast portal impl) is running."""
    try:
        r = subprocess.run(
            ["systemctl", "--user", "is-active", "gnome-remote-desktop.service"],
            capture_output=True, text=True, timeout=8)
        if r.stdout.strip() == "active":
            return True
        subprocess.run(
            ["systemctl", "--user", "start", "gnome-remote-desktop.service"],
            capture_output=True, timeout=15)
        r = subprocess.run(
            ["systemctl", "--user", "is-active", "gnome-remote-desktop.service"],
            capture_output=True, text=True, timeout=8)
        return r.stdout.strip() == "active"
    except Exception as e:  # noqa: BLE001
        logger.debug("screen: ensure_grd failed: %s", e)
        return False


# ── CLI fast path ──────────────────────────────────────────────────────────
def _cli_capture() -> Optional[Path]:
    out = _tmp_png()
    for argv, name in (
        (["grim", str(out)], "grim"),
        (["gnome-screenshot", "-f", str(out)], "gnome-screenshot"),
        (["scrot", str(out)], "scrot"),
        (["maim", str(out)], "maim"),
    ):
        if shutil.which(argv[0]) is None:
            continue
        try:
            subprocess.run(argv, timeout=15, capture_output=True, check=False)
            if out.exists() and out.stat().st_size > 200:
                logger.debug("screen: captured via %s", name)
                return out
        except Exception as e:  # noqa: BLE001
            logger.debug("screen: %s failed: %s", name, e)
    return None


# ── ScreenCast portal + PipeWire ───────────────────────────────────────────
class ScreenCapturer:
    def __init__(self) -> None:
        self._bus = None
        self._session = None
        self._pipeline = None
        self._appsink = None
        self._fd = None
        self._node_id = None
        self._started = False

    def _request_path(self, token: str) -> str:
        sender = self._bus.get_unique_name().lstrip(":").replace(".", "_")
        return f"{_PORTAL_PATH}/request/{sender}/{token}"

    def _portal_request(self, method: str, token: str, body, timeout_s: float):
        """Subscribe to Response FIRST (avoids the emit-before-listen race),
        then issue the call, then run a short-lived main loop until reply."""
        from gi.repository import Gio, GLib
        loop = GLib.MainLoop()
        box: dict = {"code": None, "results": None}

        def on_resp(_c, _s, _p, _i, _sig, params):
            box["code"], box["results"] = params.unpack()
            loop.quit()

        sub = self._bus.signal_subscribe(
            _PORTAL, "org.freedesktop.portal.Request", "Response",
            self._request_path(token), None, Gio.DBusSignalFlags.NONE, on_resp)
        try:
            self._bus.call_sync(_PORTAL, _PORTAL_PATH, _SC, method, body,
                                GLib.VariantType("(o)"), Gio.DBusCallFlags.NONE,
                                -1, None)
        except Exception as e:  # noqa: BLE001
            logger.warning("screen: %s call failed: %s", method, e)
            self._bus.signal_unsubscribe(sub)
            return None, None
        GLib.timeout_add(int(timeout_s * 1000), lambda: (loop.quit(), False)[1])
        loop.run()
        self._bus.signal_unsubscribe(sub)
        return box["code"], box["results"]

    def _setup(self) -> bool:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

        # 1) CreateSession
        t = "zc" + uuid.uuid4().hex[:8]
        code, res = self._portal_request(
            "CreateSession", t,
            GLib.Variant("(a{sv})", ({
                "handle_token": GLib.Variant("s", t),
                "session_handle_token": GLib.Variant("s", "zs" + uuid.uuid4().hex[:8]),
            },)), 20)
        if code != 0 or not res or "session_handle" not in res:
            logger.warning("screen: CreateSession failed (code %s)", code)
            return False
        self._session = res["session_handle"]

        # 2) SelectSources (monitor, embedded cursor, persistent)
        t = "zc" + uuid.uuid4().hex[:8]
        opts = {
            "handle_token": GLib.Variant("s", t),
            "types": GLib.Variant("u", 1),         # MONITOR
            "multiple": GLib.Variant("b", False),
            "cursor_mode": GLib.Variant("u", 2),   # embedded
            "persist_mode": GLib.Variant("u", 2),  # persist until revoked
        }
        saved = self._load_token()
        if saved:
            opts["restore_token"] = GLib.Variant("s", saved)
        code, _ = self._portal_request(
            "SelectSources", t, GLib.Variant("(oa{sv})", (self._session, opts)), 20)
        if code != 0:
            logger.warning("screen: SelectSources failed (code %s)", code)
            return False

        # 3) Start (one-time dialog unless a valid restore token silences it)
        t = "zc" + uuid.uuid4().hex[:8]
        code, res = self._portal_request(
            "Start", t,
            GLib.Variant("(osa{sv})",
                         (self._session, "", {"handle_token": GLib.Variant("s", t)})),
            120)
        if code != 0 or not res:
            logger.warning("screen: Start failed/cancelled (code %s)", code)
            return False
        if res.get("restore_token"):
            self._save_token(res["restore_token"])
        streams = res.get("streams") or []
        if not streams:
            logger.warning("screen: no streams returned")
            return False
        self._node_id = streams[0][0]

        # 4) OpenPipeWireRemote -> fd
        reply, fdlist = self._bus.call_with_unix_fd_list_sync(
            _PORTAL, _PORTAL_PATH, _SC, "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (self._session, {})),
            GLib.VariantType("(h)"), Gio.DBusCallFlags.NONE, -1, None, None)
        self._fd = fdlist.get(reply.unpack()[0])
        return self._fd is not None

    def _build_pipeline(self) -> bool:
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        Gst.init(None)
        desc = (
            f"pipewiresrc fd={self._fd} path={self._node_id} keepalive-time=1000 "
            f"! videoconvert ! video/x-raw,format=RGB "
            f"! appsink name=sink max-buffers=1 drop=true sync=false")
        self._pipeline = Gst.parse_launch(desc)
        self._appsink = self._pipeline.get_by_name("sink")
        self._pipeline.set_state(Gst.State.PLAYING)
        self._pipeline.get_state(Gst.SECOND * 5)
        return True

    def start(self) -> bool:
        if self._started:
            return True
        ensure_grd()
        try:
            if not self._setup() or not self._build_pipeline():
                return False
            self._started = True
            logger.info("screen: ScreenCast stream live (node %s)", self._node_id)
            return True
        except Exception as e:  # noqa: BLE001
            logger.warning("screen: ScreenCast start failed: %s", e)
            return False

    def grab(self):
        """Latest frame as a PIL.Image (RGB), or None."""
        if not self._started:
            return None
        try:
            from gi.repository import Gst
            from PIL import Image
            sample = self._appsink.emit("try-pull-sample", Gst.SECOND * 3)
            if sample is None:
                return None
            s = sample.get_caps().get_structure(0)
            w, h = s.get_value("width"), s.get_value("height")
            buf = sample.get_buffer()
            ok, mi = buf.map(Gst.MapFlags.READ)
            if not ok:
                return None
            try:
                return Image.frombytes("RGB", (w, h), bytes(mi.data),
                                       "raw", "RGB", _rowstride(w * 3), 1)
            finally:
                buf.unmap(mi)
        except Exception as e:  # noqa: BLE001
            logger.warning("screen: grab failed: %s", e)
            return None

    def save(self, path: Optional[Path] = None) -> Optional[Path]:
        img = self.grab()
        if img is None:
            return None
        out = path or _tmp_png()
        img.save(out)
        return out

    def stop(self) -> None:
        try:
            if self._pipeline is not None:
                from gi.repository import Gst
                self._pipeline.set_state(Gst.State.NULL)
        except Exception:  # noqa: BLE001
            pass
        self._started = False

    def _load_token(self) -> Optional[str]:
        try:
            return _TOKEN_FILE.read_text().strip() or None
        except Exception:  # noqa: BLE001
            return None

    def _save_token(self, tok: str) -> None:
        try:
            _TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
            _TOKEN_FILE.write_text(tok)
        except Exception as e:  # noqa: BLE001
            logger.debug("screen: couldn't save restore token: %s", e)


def _rowstride(min_bytes: int) -> int:
    """GStreamer pads rows to a multiple of 4 bytes."""
    return (min_bytes + 3) & ~3


# ── module-level convenience (lazy singleton) ──────────────────────────────
_SINGLETON: Optional[ScreenCapturer] = None


def _get_capturer() -> Optional[ScreenCapturer]:
    global _SINGLETON
    if _SINGLETON is None:
        c = ScreenCapturer()
        if not c.start():
            return None
        _SINGLETON = c
    return _SINGLETON


def capture() -> Optional[Path]:
    p = _cli_capture()
    if p:
        return p
    cap = _get_capturer()
    return cap.save() if cap else None


def cleanup(path: Optional[Path]) -> None:
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


if __name__ == "__main__":  # manual test
    logging.basicConfig(level=logging.DEBUG)
    p = capture()
    print("captured:", p, "size:", p.stat().st_size if p else None)
