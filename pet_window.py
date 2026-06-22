"""pet_window.py — the floating orb window.

A frameless, transparent, always-on-top GTK3 window that renders the orb
(orb.py) or, when sprite frames are present, a sprite (sprite.py). It is
draggable, distinguishes a click from a drag, and exposes a small API the
rest of the app drives:

    win = PetWindow(on_click=..., on_quit=..., size=160)
    win.set_state("talking", level=0.4)
    win.show_all()

Runs under XWayland (GDK_BACKEND=x11) so keep-above / self-positioning work
on GNOME/Mutter, which a native Wayland client cannot do.
"""
from __future__ import annotations

import time
from typing import Callable, Optional

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib  # noqa: E402

import orb as _orb

try:
    import sprite as _sprite  # optional; overrides the orb when art exists
except Exception:  # noqa: BLE001
    _sprite = None

_FPS = 30
_CLICK_MOVE_PX = 6      # movement under this between press/release = a click
_CLICK_TIME_S = 0.4     # and within this duration


class PetWindow(Gtk.Window):
    def __init__(
        self,
        on_click: Optional[Callable[[], None]] = None,
        on_quit: Optional[Callable[[], None]] = None,
        on_toggle_pause: Optional[Callable[[bool], None]] = None,
        size: int = 160,
    ) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._on_click = on_click
        self._on_quit = on_quit
        self._on_toggle_pause = on_toggle_pause
        self._size = size
        self._state = "idle"
        self._level = 0.0
        self._t0 = time.monotonic()
        self._paused = False

        # sprite renderer if art is available, else the procedural orb
        self._sprite = _sprite.load() if _sprite else None

        # ── frameless transparent always-on-top ──────────────────────────
        self.set_decorated(False)
        self.set_app_paintable(True)
        self.set_resizable(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_default_size(size, size)
        screen = self.get_screen()
        vis = screen.get_rgba_visual()
        if vis is not None:
            self.set_visual(vis)

        self._area = Gtk.DrawingArea()
        self._area.set_size_request(size, size)
        self._area.connect("draw", self._on_draw)
        self.add(self._area)

        # ── input ─────────────────────────────────────────────────────────
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        self.connect("button-press-event", self._on_press)
        self.connect("button-release-event", self._on_release)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("destroy", lambda *_: self._quit())

        self._press_xy = (0, 0)
        self._press_root = (0, 0)
        self._win_origin = (0, 0)
        self._press_time = 0.0
        self._dragging = False

        # Sit just ABOVE the dock: use the monitor WORK AREA (which already
        # excludes the dock + top bar), at its bottom edge, horizontally
        # centred. Falls back to full geometry if workarea isn't available.
        mon = screen.get_display().get_primary_monitor()
        try:
            geo = mon.get_workarea()
        except Exception:  # noqa: BLE001
            geo = mon.get_geometry()
        x = geo.x + (geo.width - size) // 2
        y = geo.y + geo.height - size - 6   # 6px gap above the dock
        self._place(x, y)
        self._pinned = (x, y)   # the location the orb is pinned to

        GLib.timeout_add(int(1000 / _FPS), self._tick)
        # Pin: re-assert sticky (all workspaces) + always-on-top + position so
        # the compositor / app switches can't drift or hide it.
        GLib.timeout_add_seconds(2, self._reassert_pin)

    # ── public API ──────────────────────────────────────────────────────
    def set_state(self, state: str, level: float = 0.0) -> None:
        self._state = state
        self._level = max(0.0, min(1.0, level))

    def position(self) -> tuple[int, int]:
        return self.get_position()

    # ── placement / pinning ──────────────────────────────────────────────
    def _place(self, x: int, y: int) -> None:
        self.move(int(x), int(y))

    def _reassert_pin(self) -> bool:
        """Keep the orb pinned: visible on every workspace, always on top, and
        back at its pinned spot if anything moved it (unless mid-drag)."""
        try:
            self.stick()                 # show on all workspaces
        except Exception:  # noqa: BLE001
            pass
        if not self._dragging and getattr(self, "_pinned", None):
            px, py = self._pinned
            if tuple(self.get_position()) != (int(px), int(py)):
                self.move(int(px), int(py))
            self.set_keep_above(True)
        return True  # keep the pin-watcher alive

    # ── rendering ───────────────────────────────────────────────────────
    def _tick(self) -> bool:
        self._area.queue_draw()
        return True  # keep the timeout alive

    def _on_draw(self, _area, cr) -> bool:
        # clear to fully transparent
        cr.set_source_rgba(0, 0, 0, 0)
        cr.set_operator(0)  # CLEAR
        cr.paint()
        cr.set_operator(1)  # OVER
        t = time.monotonic() - self._t0
        state = "idle" if self._paused else self._state
        if self._sprite is not None:
            self._sprite.draw(cr, self._size, t, state, self._level)
        else:
            _orb.draw(cr, self._size, t, state, self._level)
        return False

    # ── input handling ──────────────────────────────────────────────────
    def _on_press(self, _w, ev) -> bool:
        if ev.button == 3:  # right-click → menu
            self._show_menu(ev)
            return True
        if ev.button == 1:
            self._press_xy = (ev.x, ev.y)
            self._press_root = (ev.x_root, ev.y_root)
            self._win_origin = self.get_position()
            self._press_time = time.monotonic()
            self._dragging = False
        return True

    def _on_motion(self, _w, ev) -> bool:
        if not (ev.state & Gdk.ModifierType.BUTTON1_MASK):
            return False
        dx = ev.x_root - self._press_root[0]
        dy = ev.y_root - self._press_root[1]
        if abs(dx) > _CLICK_MOVE_PX or abs(dy) > _CLICK_MOVE_PX:
            self._dragging = True
            self.move(int(self._win_origin[0] + dx), int(self._win_origin[1] + dy))
        return True

    def _on_release(self, _w, ev) -> bool:
        if ev.button != 1:
            return True
        dt = time.monotonic() - self._press_time
        if not self._dragging and dt < _CLICK_TIME_S:
            if self._on_click:
                self._on_click()
        elif self._dragging:
            # Re-pin to wherever you dropped it.
            self._pinned = tuple(self.get_position())
        self._dragging = False
        return True

    # ── right-click menu ────────────────────────────────────────────────
    def _show_menu(self, ev) -> None:
        menu = Gtk.Menu()

        pause = Gtk.CheckMenuItem(label="Pause all actions")
        pause.set_active(self._paused)
        pause.connect("toggled", self._on_pause_toggled)
        menu.append(pause)

        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", lambda *_: self._quit())
        menu.append(quit_item)

        menu.show_all()
        menu.popup_at_pointer(ev)

    def _on_pause_toggled(self, item) -> None:
        self._paused = item.get_active()
        if self._on_toggle_pause:
            self._on_toggle_pause(self._paused)

    def _quit(self) -> None:
        if self._on_quit:
            self._on_quit()
        Gtk.main_quit()
