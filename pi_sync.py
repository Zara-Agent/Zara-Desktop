"""pi_sync.py — keep the desktop orb's brain in step with the Pi's Zara.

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
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

logger = logging.getLogger("pi_sync")

PI_HOST = os.environ.get("ZARA_PI_HOST", "youruser@192.168.0.2")
PI_KEY = os.environ.get("ZARA_PI_KEY", os.path.expanduser("~/.ssh/zara_ed25519"))
PI_ROOT = os.environ.get("ZARA_PI_ROOT", "/opt/zara")

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
LOCAL_MEM = Path(os.environ.get("MEMORY_LAYER_DIR", HERE / ".memory"))

# `ssh` picks up the gnome-keyring agent by default, which offers the wrong
# key and gets refused; SSH_AUTH_SOCK= + IdentitiesOnly pins zara_ed25519.
_SSH_BASE = ["ssh", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
             "-o", "ConnectTimeout=10", "-i", PI_KEY]
_ENV_NO_AGENT = {**os.environ, "SSH_AUTH_SOCK": ""}

_HEAD_RE = re.compile(r"^##\s+(\d{2}:\d{2}:\d{2})\s+—\s+(user|assistant)\s*$")


# ── markdown <-> blocks ──────────────────────────────────────────────────────
def parse_day(text: str) -> dict[tuple[str, str], str]:
    """Parse one day file into {(HH:MM:SS, role): content}.

    Inverse of memory_layer.format.render_turn_block: content lines are
    blockquoted with a '> ' prefix and two trailing spaces as a hard break,
    and an empty line renders as a bare '>'.

    Every *blank* line is therefore structural (the mandatory one after the
    heading, and the separator between blocks) — a blank line inside content
    is encoded as '>', never as an empty line. So blanks are skipped, and
    trailing '>' lines are kept: they are real trailing newlines.
    """
    blocks: dict[tuple[str, str], str] = {}
    key: tuple[str, str] | None = None
    lines: list[str] = []

    def flush() -> None:
        if key is not None:
            blocks[key] = "\n".join(lines)

    for raw in text.split("\n"):
        m = _HEAD_RE.match(raw)
        if m:
            flush()
            key, lines = (m.group(1), m.group(2)), []
            continue
        if key is None:
            continue                      # preamble before the first heading
        if raw == ">":
            lines.append("")
        elif raw.startswith("> "):
            body = raw[2:]
            lines.append(body[:-2] if body.endswith("  ") else body)
    flush()
    return blocks


def read_tree(base: Path) -> dict[str, dict[tuple[str, str], str]]:
    """{day: {(time, role): content}} for every day file under `base`."""
    out: dict[str, dict[tuple[str, str], str]] = {}
    if not base.is_dir():
        return out
    for p in sorted(base.glob("*.md")):
        day = p.stem
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            continue                      # changelog.md et al are not day files
        try:
            out[day] = parse_day(p.read_text(encoding="utf-8"))
        except Exception as e:            # noqa: BLE001
            logger.warning("skipping unreadable %s: %s", p, e)
    return out


def diff_trees(src, dst) -> list[tuple[str, str, str, str]]:
    """Blocks present in `src` but missing from `dst` -> [(day, time, role, content)]."""
    missing = []
    for day, blocks in src.items():
        have = dst.get(day, {})
        for (time, role), content in blocks.items():
            if (time, role) not in have:
                missing.append((day, time, role, content))
    return sorted(missing)


# ── remote helpers ───────────────────────────────────────────────────────────
def _ssh(cmd: str, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(_SSH_BASE + [PI_HOST, cmd], env=_ENV_NO_AGENT,
                          capture_output=True, text=True, **kw)


def _scp(src: str, dst: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["scp", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
         "-o", "ConnectTimeout=10", "-i", PI_KEY, src, dst],
        env=_ENV_NO_AGENT, capture_output=True, text=True)


def pi_reachable() -> bool:
    return _ssh("true").returncode == 0


def pull_persona() -> list[str]:
    """Pull the files that define who Zara is. Returns a list of what changed."""
    changed = []
    wanted = [("core/system_prompt.py", REPO / "core" / "system_prompt.py"),
              (".memory/changelog.md", REPO / ".memory" / "changelog.md")]
    for rel, dest in wanted:
        with tempfile.NamedTemporaryFile(suffix=dest.name, delete=False) as tf:
            tmp = Path(tf.name)
        try:
            r = _scp(f"{PI_HOST}:{PI_ROOT}/{rel}", str(tmp))
            if r.returncode != 0 or not tmp.stat().st_size:
                logger.warning("persona pull failed for %s: %s", rel, r.stderr.strip())
                continue
            new = tmp.read_bytes()
            if dest.exists() and dest.read_bytes() == new:
                continue
            if dest.exists():
                # Never clobber a local edit without a way back.
                bak = dest.with_suffix(dest.suffix + ".bak-pisync")
                bak.write_bytes(dest.read_bytes())
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(new)
            changed.append(rel)
        finally:
            tmp.unlink(missing_ok=True)
    return changed


def pull_memory_md(staging: Path) -> bool:
    """Copy the Pi's day files into `staging` (read-only; we never rsync onto
    the live store — the merge below is what touches it)."""
    staging.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        ["rsync", "-az", "--include=*/", "--include=????-??-??.md", "--exclude=*",
         "-e", " ".join(_SSH_BASE),
         f"{PI_HOST}:{PI_ROOT}/.memory/", f"{staging}/"],
        env=_ENV_NO_AGENT, capture_output=True, text=True)
    if r.returncode != 0:
        logger.error("rsync pull failed: %s", r.stderr.strip())
        return False
    return True


def push_blocks(blocks: list[tuple[str, str, str, str]]) -> int:
    """Replay laptop-only blocks into the Pi's store via its own Store, so the
    Pi's index and markdown stay consistent (and the new flock keeps us from
    racing the live telegram/discord writers)."""
    if not blocks:
        return 0
    payload = [{"day": d, "ts": t, "role": r, "content": c} for d, t, r, c in blocks]
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        json.dump(payload, tf)
        tmp = tf.name
    try:
        if _scp(tmp, f"{PI_HOST}:/tmp/zara_sync_blocks.json").returncode != 0:
            logger.error("failed to ship blocks to the Pi")
            return 0
        if _scp(str(HERE / "_pi_replay.py"),
                f"{PI_HOST}:/tmp/_pi_replay.py").returncode != 0:
            logger.error("failed to ship the replay script")
            return 0
        # PYTHONPATH, because the script runs from /tmp: sys.path[0] would be
        # /tmp and `memory_layer` wouldn't import. cwd stays the repo root so
        # Store() resolves .memory the same way the live bots do.
        r = _ssh(f"cd {PI_ROOT} && PYTHONPATH={PI_ROOT} .venv/bin/python "
                 f"/tmp/_pi_replay.py /tmp/zara_sync_blocks.json")
        if r.returncode != 0:
            logger.error("remote replay failed: %s", (r.stderr or r.stdout).strip())
            return 0
        return int((r.stdout or "0").strip().split()[-1])
    finally:
        os.unlink(tmp)


# ── main ─────────────────────────────────────────────────────────────────────
def sync(pull_only: bool = False, dry_run: bool = False) -> int:
    if not pi_reachable():
        logger.warning("Pi unreachable — orb will run on its local memory only")
        return 1

    if dry_run:
        logger.info("DRY RUN — nothing will be written")
    else:
        persona = pull_persona()
        logger.info("persona: %s", ", ".join(persona) if persona
                    else "already up to date")

    with tempfile.TemporaryDirectory(prefix="zara-pimem-") as td:
        staging = Path(td)
        if not pull_memory_md(staging):
            return 1

        remote = read_tree(staging)
        local = read_tree(LOCAL_MEM)

        incoming = diff_trees(remote, local)
        outgoing = diff_trees(local, remote)

        if dry_run:
            logger.info("would pull %d turns from the Pi (%d days)",
                        len(incoming), len({d for d, *_ in incoming}))
            logger.info("would push %d turns to the Pi (%d days)",
                        len(outgoing), len({d for d, *_ in outgoing}))
            return 0

        # Pi -> laptop
        if incoming:
            sys.path.insert(0, str(REPO))
            from memory_layer.store import Store
            store = Store(LOCAL_MEM)
            for day, time, role, content in incoming:
                store.append_turn(day, time, role, content)
        logger.info("pulled %d turns from the Pi", len(incoming))

        # laptop -> Pi
        if not pull_only:
            pushed = push_blocks(outgoing)
            logger.info("pushed %d/%d turns to the Pi", pushed, len(outgoing))

    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="two-way sync of Zara's brain")
    ap.add_argument("--pull", action="store_true", help="Pi -> laptop only")
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would move, write nothing")
    ap.add_argument("--quiet", action="store_true", help="warnings and errors only")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING if args.quiet else logging.INFO,
                        format="pi_sync: %(message)s")
    return sync(pull_only=args.pull, dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
