# `chat_panel.py`

*210 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
chat_panel.py — a minimal chat overlay for the orb.

Design: no bubbles, no header, no buttons — just plain text flowing UP above a
single input field. Your line and Zara's line are distinguished only by a subtle
colour. The transcript is transparent so it floats over the desktop; the input
field has a faint backing so it's findable. Enter sends, Esc hides, and a small
🎤 icon inside the field triggers voice input.

API (kept stable for main.py):
    panel = ChatPanel(on_submit=fn, on_mic=fn)
    panel.toggle(anchor=(x, y))
    panel.add_message("user"|"zara", text)
    panel.set_status("reading config…") / panel.clear_status()
    panel.set_listening(True|False)
    panel.get_visible()
```

## What it uses

Other code this file pulls in:

`__future__`, `gi`, `gi.repository`, `typing`

## Settings it defines

`_CSS`

## Things (classes) it defines

### `ChatPanel` — built on `Gtk.Window`

What it can do:

- `__init__(self, on_submit: Callable[[str], None], on_mic: Optional[Callable[[], None]]=None)`
- `toggle(self, anchor: tuple[int, int])`
- `open(self, anchor: tuple[int, int])`
- `add_message(self, role: str, text: str)`
- `set_status(self, text: str)`
- `clear_status(self)`
- `set_listening(self, on: bool)`
- `_on_icon(self, _entry, _pos, _ev)`
- `_submit(self, *_a)`
- `_on_key(self, _e, ev)`
- `_scroll_to_bottom(self)`
