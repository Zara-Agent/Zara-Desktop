"""_pi_replay.py — Pi-side half of pi_sync.py. Shipped to /tmp and run there.

Reads a JSON list of {day, ts, role, content} and appends each through the Pi's
own Store, so the markdown and the sqlite index stay consistent. append_turn is
idempotent on (day, ts, role), so replaying a block the Pi already has is a
no-op and re-running is safe.

Prints "appended <n>" — pi_sync parses the last token.
"""
import json
import sys

from memory_layer.store import Store


def main() -> int:
    blocks = json.loads(open(sys.argv[1], encoding="utf-8").read())
    store = Store()          # cwd/.memory — the caller cds into the repo root
    n = 0
    for b in blocks:
        before = store.read_day(b["day"])
        store.append_turn(b["day"], b["ts"], b["role"], b["content"])
        if store.read_day(b["day"]) != before:
            n += 1
    print(f"appended {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
