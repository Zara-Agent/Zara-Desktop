# `bubble.py`

*133 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
bubble.py — Zara's speech bubble.

A frameless, transparent, always-on-top window that draws a rounded speech
bubble with a tail and word-wrapped text, positioned next to the orb. It
auto-sizes to the text and fades out after a timeout.

    bubble = Bubble()
    bubble.say("hey, what are you working on?", anchor=(x, y))

Phase 1 uses it for canned text; later phases feed it real replies and the
Allow/Deny confirm UI hangs off the same window class.
```

## What it uses

Other code this file pulls in:

`__future__`, `gi`, `gi.repository`, `math`, `typing`

## Settings it defines

`_MAX_W`, `_PAD`, `_RADIUS`, `_FONT`, `_BG`, `_FG`

## Things (classes) it defines

### `Bubble` — built on `Gtk.Window`

What it can do:

- `__init__(self)`
- `say(self, text: str, anchor: tuple[int, int], timeout_s: float=8.0)` — Show `text` near `anchor` (top-right corner of the orb).
- `queue_draw_all(self)`
- `_hide(self)`
- `_measure(self, text: str)`
- `_on_draw(self, area, cr)`

## Jobs (functions) it defines

- `_rounded_rect(cr, x, y, w, h, r)`
