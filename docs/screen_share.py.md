# `screen_share.py`

*116 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
screen_share.py — serve the laptop screen INTO Discord #pc, as images.

Discord bots can't do true "Go Live" video, so we post screenshots to #pc:
  show_screen()        -> one shot into #pc
  stream_screen(s, i)  -> a refreshing near-live feed: one frame every i sec
                          for s sec (capped), so #pc shows the screen ~live
  stop_screen_stream() -> stop an ongoing feed

Reuses the watcher's existing ScreenCast session (set via set_capturer) so it
doesn't open a second capture / re-trigger the share prompt. Honest: if capture
or the #pc webhook isn't ready, it says so — never a fake "shared".
```

## What it uses

Other code this file pulls in:

`__future__`, `io`, `logging`, `threading`, `time`

## Settings it defines

`TOOLS`

## Jobs (functions) it defines

- `set_capturer(cap)`
- `_png()`
- `show_screen()`
- `stream_screen(seconds: int=60, interval: int=4)` — Post a frame every `interval`s for `seconds` (near-live feed) into #pc.
- `stop_screen_stream()`
