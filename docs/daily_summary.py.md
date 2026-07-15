# `daily_summary.py`

*124 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
daily_summary.py — push a daily memory summary FROM THE DESKTOP too.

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
```

## What it uses

Other code this file pulls in:

`__future__`, `datetime`, `logging`, `os`, `pathlib`

## Settings it defines

`_MARK`

## Jobs (functions) it defines

- `_today()`
- `_already_done_today()`
- `_mark_done()`
- `_summarize(store)` — LLM 1-2 line summary of the most recent memory entries.
- `push_daily_summary(force: bool=False)` — Write today's desktop summary to the day file and archive it to the shared GitHub memory repo.
