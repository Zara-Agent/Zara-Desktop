# `pi_sync.py`

*274 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
pi_sync.py — keep the desktop orb's brain in step with the Pi's Zara.

The orb runs its own local gateway (it needs the desktop tools and the local
model), so it can't just proxy to the Pi. Instead it shares the two things
that make Zara *herself*:

  1. **Persona** — ``core/system_prompt.py`` + ``.memory/changelog.md`` are
     pulled from the Pi. The laptop checkout drifts (it was 3 weeks stale,
     missing the no-roast rule and the reply-in-Hinglish rule), and a stale
     prompt is a different Zara.
  2. **Memory** — the ``.memory/`` day files are merged **both ways**, so a
     conversation at the desk is remembered on Telegram and vice versa.

Why a merge and not an rsync: rsync resolves a two-way conflict by picking a
winner, and on the same day file that silently drops the other side's turns.
Day files are append-only blocks keyed by ``(day, HH:MM:SS, role)``, which is
exactly ``Store.append_turn``'s idempotency key — so replaying the blocks the
other side is missing is a conflict-free union. Re-running is a no-op.

Usage:
    python3 pi_sync.py            # two-way memory merge + persona pull
    python3 pi_sync.py --pull     # Pi -> laptop only
    python3 pi_sync.py --quiet    # for the run.sh startup path
```

## What it uses

Other code this file pulls in:

`__future__`, `argparse`, `json`, `logging`, `os`, `pathlib`, `re`, `subprocess`, `sys`, `tempfile`

## Settings it defines

`PI_HOST`, `PI_KEY`, `PI_ROOT`, `HERE`, `REPO`, `LOCAL_MEM`, `_SSH_BASE`, `_ENV_NO_AGENT`, `_HEAD_RE`

## Jobs (functions) it defines

- `parse_day(text: str)` — Parse one day file into {(HH:MM:SS, role): content}.
- `read_tree(base: Path)` — {day: {(time, role): content}} for every day file under `base`.
- `diff_trees(src, dst)` — Blocks present in `src` but missing from `dst` -> [(day, time, role, content)].
- `_ssh(cmd: str, **kw)`
- `_scp(src: str, dst: str)`
- `pi_reachable()`
- `pull_persona()` — Pull the files that define who Zara is.
- `pull_memory_md(staging: Path)` — Copy the Pi's day files into `staging` (read-only; we never rsync onto the live store
- `push_blocks(blocks: list[tuple[str, str, str, str]])` — Replay laptop-only blocks into the Pi's store via its own Store, so the Pi's index and markdown stay consistent (and the new flock keeps us from racing the live telegram/discord writers).
- `sync(pull_only: bool=False, dry_run: bool=False)`
- `main()`
