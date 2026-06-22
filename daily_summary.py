"""daily_summary.py — push a daily memory summary FROM THE DESKTOP too.

The phone already runs cron.memory_jobs (summarize recent memory → write the
day file → archive to the shared GitHub memory repo). This does the same from
the laptop, so days you spend on the desktop also get summarized and backed up
to the SAME repo. Both sources append to dated day files in the shared .memory/
store, so they merge in the archive — the summary block is tagged "(desktop)"
so you can tell where it came from.

Driven by the orb: main.py schedules an ~hourly check; we write at most one
desktop summary per calendar day (guarded by a marker file).

Setup: pushing needs ~/.agent_env to hold the GitHub PAT + repo (same file the
phone uses). Without it, the summary is still written to the local day file; the
archive step just reports it couldn't push, and we don't mark the day done so a
later run can retry once credentials exist.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path

logger = logging.getLogger("zara-orb.summary")

_MARK = Path(os.path.expanduser(
    os.environ.get("ZARA_ORB_HOME", "~/.zara-orb"))) / "last_summary_day"


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _already_done_today() -> bool:
    try:
        return _MARK.read_text().strip() == _today()
    except Exception:  # noqa: BLE001
        return False


def _mark_done() -> None:
    try:
        _MARK.parent.mkdir(parents=True, exist_ok=True)
        _MARK.write_text(_today())
    except Exception as e:  # noqa: BLE001
        logger.debug("could not write summary marker: %s", e)


def _summarize(store) -> str | None:
    """LLM 1-2 line summary of the most recent memory entries. Returns the
    text, or None if there's nothing to summarize / the model is unreachable."""
    from core.config import MODEL, OLLAMA_URL
    import requests

    entries = []
    for e in store.iter_entries():
        entries.append(e)
        if len(entries) >= 20:
            break
    if not entries:
        return None
    joined = "\n".join(
        f"[{e.day} {e.ts_iso[-8:]}] {e.role}: {e.preview}" for e in entries)
    url = OLLAMA_URL.rstrip("/").removesuffix("/api/chat") + "/api/generate"
    payload = {
        "model": MODEL,
        "prompt": ("Summarize these recent turns into 1-2 sentences for an "
                   "end-of-day memory entry. Keep the user ('Owner') as the "
                   "subject. No preamble.\n\n" + joined),
        "stream": False,
        "options": {"num_predict": 200, "temperature": 0.3},
    }
    r = requests.post(url, json=payload, timeout=60)
    r.raise_for_status()
    return (r.json().get("response") or "").strip() or None


def push_daily_summary(force: bool = False) -> str:
    """Write today's desktop summary to the day file and archive it to the
    shared GitHub memory repo. Idempotent per day. Returns a status string."""
    if not force and _already_done_today():
        return "skip (already summarized today)"
    try:
        from memory_layer.store import Store
        from memory_layer.paths import day_path
        store = Store()

        summary = _summarize(store)
        if not summary:
            return "skip (nothing to summarize)"

        ts = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        block = f"\n## Summary (desktop, {ts})\n{summary}\n"
        with open(day_path(_today()), "a", encoding="utf-8") as f:
            f.write(block)

        # Push to the shared repo. Keep local day files (phone may push too;
        # don't prune from under it).
        pushed = False
        try:
            from memory_layer.archive import archive_to_github
            result = archive_to_github(store, prune_after_push=False)
            pushed = bool(getattr(result, "pushed", False)) and not getattr(
                result, "error", None)
            if getattr(result, "error", None):
                logger.warning("desktop summary: archive error: %s", result.error)
        except Exception as e:  # noqa: BLE001
            logger.warning("desktop summary: archive failed (%s)", e)

        if pushed:
            _mark_done()
            return f"ok (summary written + pushed): {summary[:80]}"
        # Wrote locally but couldn't push — don't mark done, retry later.
        return f"wrote locally, push pending: {summary[:80]}"
    except Exception as e:  # noqa: BLE001
        logger.warning("desktop daily summary failed: %s", e)
        return f"err ({e})"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(push_daily_summary(force=True))
