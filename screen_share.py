"""screen_share.py — serve the laptop screen INTO Discord #pc, as images.

Discord bots can't do true "Go Live" video, so we post screenshots to #pc:
  show_screen()        -> one shot into #pc
  stream_screen(s, i)  -> a refreshing near-live feed: one frame every i sec
                          for s sec (capped), so #pc shows the screen ~live
  stop_screen_stream() -> stop an ongoing feed

Reuses the watcher's existing ScreenCast session (set via set_capturer) so it
doesn't open a second capture / re-trigger the share prompt. Honest: if capture
or the #pc webhook isn't ready, it says so — never a fake "shared".
"""
from __future__ import annotations

import io
import logging
import threading
import time

logger = logging.getLogger("zara-orb.screenshare")

_capturer = None                  # the watcher's screen.ScreenCapturer (shared)
_streaming = threading.Event()


def set_capturer(cap) -> None:
    global _capturer
    _capturer = cap


def _png() -> bytes | None:
    cap = _capturer
    if cap is None:
        try:
            import screen
            cap = screen.ScreenCapturer()
            cap.start()
        except Exception as e:  # noqa: BLE001
            logger.warning("no screen capturer: %s", e)
            return None
    try:
        img = cap.grab()
    except Exception as e:  # noqa: BLE001
        logger.warning("grab failed: %s", e)
        return None
    if img is None:
        return None
    try:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception as e:  # noqa: BLE001
        logger.warning("encode failed: %s", e)
        return None


def show_screen() -> dict:
    import orb_server
    if not orb_server.webhook_ready():
        return {"status": "error",
                "message": "no #pc channel connected yet — restart the Discord bot first"}
    png = _png()
    if not png:
        return {"status": "error",
                "message": "couldn't capture the screen (screen-share permission may be needed)"}
    ok = orb_server.post_image(png, "🖥️ here's the screen")
    return {"status": "ok" if ok else "error",
            "message": "posted the screen to #pc" if ok else "post to #pc failed"}


def stream_screen(seconds: int = 60, interval: int = 4) -> dict:
    """Post a frame every `interval`s for `seconds` (near-live feed) into #pc."""
    import orb_server
    if not orb_server.webhook_ready():
        return {"status": "error", "message": "no #pc channel connected yet"}
    if _streaming.is_set():
        return {"status": "ok", "message": "already streaming the screen to #pc"}
    seconds = max(5, min(int(seconds or 60), 600))
    interval = max(2, min(int(interval or 4), 30))   # >=2s respects webhook rate limits

    def run():
        _streaming.set()
        end = time.time() + seconds
        try:
            from security.broker import BROKER
        except Exception:  # noqa: BLE001
            BROKER = None
        n = 0
        while _streaming.is_set() and time.time() < end:
            if BROKER is not None and getattr(BROKER, "paused", False):
                break          # panic/pause stops the feed instantly
            png = _png()
            if png:
                orb_server.post_image(png, "")
                n += 1
            time.sleep(interval)
        _streaming.clear()
        logger.info("screen feed ended (%d frames)", n)

    threading.Thread(target=run, daemon=True).start()
    return {"status": "ok",
            "message": f"streaming the screen to #pc every {interval}s for {seconds}s"}


def stop_screen_stream() -> dict:
    was = _streaming.is_set()
    _streaming.clear()
    return {"status": "ok",
            "message": "stopped the screen feed" if was else "no feed was running"}


TOOLS = {
    "show_screen": show_screen, "stream_screen": stream_screen,
    "stop_screen_stream": stop_screen_stream,
}
