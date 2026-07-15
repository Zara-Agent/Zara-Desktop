# `_pi_replay.py`

*31 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
_pi_replay.py — Pi-side half of pi_sync.py. Shipped to /tmp and run there.

Reads a JSON list of {day, ts, role, content} and appends each through the Pi's
own Store, so the markdown and the sqlite index stay consistent. append_turn is
idempotent on (day, ts, role), so replaying a block the Pi already has is a
no-op and re-running is safe.

Prints "appended <n>" — pi_sync parses the last token.
```

## What it uses

Other code this file pulls in:

`json`, `memory_layer.store`, `sys`

## Jobs (functions) it defines

- `main()`
