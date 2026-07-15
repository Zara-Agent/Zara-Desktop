# `pet_window.py`

*219 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
pet_window.py — the floating orb window.

A frameless, transparent, always-on-top GTK3 window that renders the orb
(orb.py) or, when sprite frames are present, a sprite (sprite.py). It is
draggable, distinguishes a click from a drag, and exposes a small API the
rest of the app drives:

    win = PetWindow(on_click=..., on_quit=..., size=160)
    win.set_state("talking", level=0.4)
    win.show_all()

Runs under XWayland (GDK_BACKEND=x11) so keep-above / self-positioning work
on GNOME/Mutter, which a native Wayland client cannot do.
```

## What it uses

Other code this file pulls in:

`__future__`, `gi`, `gi.repository`, `orb`, `time`, `typing`

## Settings it defines

`_FPS`, `_CLICK_MOVE_PX`, `_CLICK_TIME_S`

## Things (classes) it defines

### `PetWindow` — built on `Gtk.Window`

What it can do:

- `__init__(self, on_click: Optional[Callable[[], None]]=None, on_quit: Optional[Callable[[], None]]=None, on_toggle_pause: Optional[Callable[[bool], None]]=None, size: int=160)`
- `set_state(self, state: str, level: float=0.0)`
- `position(self)`
- `_place(self, x: int, y: int)`
- `_reassert_pin(self)` — Keep the orb pinned: visible on every workspace, always on top, and back at its pinned spot if anything moved it (unless mid-drag).
- `_tick(self)`
- `_on_draw(self, _area, cr)`
- `_on_press(self, _w, ev)`
- `_on_motion(self, _w, ev)`
- `_on_release(self, _w, ev)`
- `_show_menu(self, ev)`
- `_on_pause_toggled(self, item)`
- `_quit(self)`
