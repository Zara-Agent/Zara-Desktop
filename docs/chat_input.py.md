# `chat_input.py`

*98 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
chat_input.py — the little 'talk to Zara' text box.

A frameless, transparent, always-on-top window with a single rounded text entry
that pops up next to the orb. Type a message + Enter to send it to her; Esc (or
clicking away / submitting empty) dismisses it.

    chat = ChatInput(on_submit=lambda text: ...)
    chat.open(anchor=(orb_x, orb_y))

Unlike the orb window (which refuses focus), this one DOES take keyboard focus
so you can type into it.
```

## What it uses

Other code this file pulls in:

`__future__`, `gi`, `gi.repository`, `typing`

## Settings it defines

`_WIDTH`, `_CSS`

## Things (classes) it defines

### `ChatInput` — built on `Gtk.Window`

What it can do:

- `__init__(self, on_submit: Callable[[str], None])`
- `open(self, anchor: tuple[int, int])` — Show the box near `anchor` (the orb's top-left) and grab focus.
- `_on_activate(self, entry)`
- `_on_key(self, _entry, ev)`
