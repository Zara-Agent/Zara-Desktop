"""watcher.py — always-on screen awareness.

Holds one persistent ScreenCapturer and, on a background thread, periodically
grabs a frame and runs vision on it, caching the latest description. The orb's
click handler reads the cached description for an instant, screen-aware reply
(re-grabbing only if the cache is stale).

    w = Watcher(interval=30)
    w.start()                      # opens the stream (one-time grant)
    desc, age = w.latest()         # cached description + seconds since
    desc = w.fresh()               # force a fresh capture+vision now
    w.pause() / w.resume() / w.stop()

The vision call is blocking (~seconds), so it runs off the GTK thread; the
cached string is guarded by a lock. Pause stops all capture (privacy/panic).
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Optional, Callable

import screen
import vision

logger = logging.getLogger(__name__)


class Watcher:
    def __init__(self, interval: float = 30.0,
                 on_update: Optional[Callable[[str], None]] = None,
                 stale_after: float = 60.0) -> None:
        self.interval = interval
        self.stale_after = stale_after
        self._on_update = on_update
        self._cap = screen.ScreenCapturer()
        self._desc = ""
        self._ts = 0.0
        self._lock = threading.Lock()
        self._paused = threading.Event()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._ready = False

    # ── lifecycle ───────────────────────────────────────────────────────
    def start(self) -> bool:
        self._ready = self._cap.start()
        if not self._ready:
            logger.warning("watcher: screen capture unavailable")
            return False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._cap.stop()

    def pause(self) -> None:
        self._paused.set()

    def resume(self) -> None:
        self._paused.clear()

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    # ── cache access ────────────────────────────────────────────────────
    def latest(self) -> tuple[str, float]:
        """Cached (description, age_seconds)."""
        with self._lock:
            age = time.monotonic() - self._ts if self._ts else 1e9
            return self._desc, age

    def fresh(self) -> str:
        """Capture + describe right now (used on click if cache is stale)."""
        if not self._ready or self._paused.is_set():
            desc, _ = self.latest()
            return desc
        img = self._cap.grab()
        if img is None:
            return self.latest()[0]
        desc = vision.describe_screen(img)
        if desc:
            self._store(desc)
        return desc or self.latest()[0]

    def description_for_click(self) -> str:
        """Best description for a click: cached if recent, else fresh."""
        desc, age = self.latest()
        if desc and age < self.stale_after:
            return desc
        return self.fresh()

    # ── worker ──────────────────────────────────────────────────────────
    def _store(self, desc: str) -> None:
        with self._lock:
            self._desc = desc
            self._ts = time.monotonic()
        if self._on_update:
            try:
                self._on_update(desc)
            except Exception:  # noqa: BLE001
                pass

    def _run(self) -> None:
        while not self._stop.is_set():
            if not self._paused.is_set():
                try:
                    img = self._cap.grab()
                    if img is not None:
                        desc = vision.describe_screen(img)
                        if desc:
                            self._store(desc)
                            logger.debug("watcher: %s", desc[:80])
                except Exception as e:  # noqa: BLE001
                    logger.debug("watcher: tick failed: %s", e)
            # sleep in small steps so stop/pause react quickly
            slept = 0.0
            while slept < self.interval and not self._stop.is_set():
                time.sleep(0.5)
                slept += 0.5


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    w = Watcher(interval=10)
    if not w.start():
        raise SystemExit("capture unavailable")
    try:
        time.sleep(3)
        print("FRESH:", w.fresh()[:200])
        time.sleep(12)
        d, age = w.latest()
        print(f"CACHED (age {age:.0f}s):", d[:200])
    finally:
        w.stop()
