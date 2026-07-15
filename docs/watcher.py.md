# `watcher.py`

*142 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
watcher.py — always-on screen awareness.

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
```

## What it uses

Other code this file pulls in:

`__future__`, `logging`, `screen`, `threading`, `time`, `typing`, `vision`

## Things (classes) it defines

### `Watcher`

What it can do:

- `__init__(self, interval: float=30.0, on_update: Optional[Callable[[str], None]]=None, stale_after: float=60.0)`
- `start(self)`
- `stop(self)`
- `pause(self)`
- `resume(self)`
- `paused(self)`
- `latest(self)` — Cached (description, age_seconds).
- `fresh(self)` — Capture + describe right now (used on click if cache is stale).
- `description_for_click(self)` — Best description for a click: cached if recent, else fresh.
- `_store(self, desc: str)`
- `_run(self)`
