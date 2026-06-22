"""chat_input.py — the little 'talk to Zara' text box.

A frameless, transparent, always-on-top window with a single rounded text entry
that pops up next to the orb. Type a message + Enter to send it to her; Esc (or
clicking away / submitting empty) dismisses it.

    chat = ChatInput(on_submit=lambda text: ...)
    chat.open(anchor=(orb_x, orb_y))

Unlike the orb window (which refuses focus), this one DOES take keyboard focus
so you can type into it.
"""
from __future__ import annotations

from typing import Callable, Optional

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib  # noqa: E402

_WIDTH = 320

_CSS = b"""
.zara-chat-entry {
    background: rgba(16, 16, 26, 0.96);
    color: #f0f0ff;
    border: 1px solid rgba(140, 120, 255, 0.55);
    border-radius: 14px;
    padding: 10px 14px;
    font-size: 14px;
    caret-color: #b9a8ff;
}
.zara-chat-entry:focus { border-color: rgba(170, 150, 255, 0.95); }
.zara-chat-entry selection { background: rgba(140, 120, 255, 0.45); }
"""


class ChatInput(Gtk.Window):
    def __init__(self, on_submit: Callable[[str], None]) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._on_submit = on_submit

        self.set_decorated(False)
        self.set_app_paintable(True)
        self.set_resizable(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        screen = self.get_screen()
        vis = screen.get_rgba_visual()
        if vis is not None:
            self.set_visual(vis)

        prov = Gtk.CssProvider()
        prov.load_from_data(_CSS)
        Gtk.StyleContext.add_provider_for_screen(
            screen, prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self._entry = Gtk.Entry()
        self._entry.set_placeholder_text("Talk to Zara…  (Enter to send, Esc to close)")
        self._entry.set_width_chars(34)
        self._entry.get_style_context().add_class("zara-chat-entry")
        self._entry.connect("activate", self._on_activate)
        self._entry.connect("key-press-event", self._on_key)
        self.add(self._entry)

        # dismiss when focus leaves (clicked away)
        self.connect("focus-out-event", lambda *_: (self.hide(), False)[1])

    # ── public ────────────────────────────────────────────────────────────
    def open(self, anchor: tuple[int, int]) -> None:
        """Show the box near `anchor` (the orb's top-left) and grab focus."""
        ax, ay = anchor
        self.resize(_WIDTH, 44)
        x = max(10, ax - _WIDTH - 12)   # to the left of the orb, like the bubble
        y = max(10, ay)
        self.move(int(x), int(y))
        self._entry.set_text("")
        self.show_all()
        self.present()
        # grabbing focus right after map is more reliable via idle
        GLib.idle_add(self._entry.grab_focus)

    # ── handlers ──────────────────────────────────────────────────────────
    def _on_activate(self, entry) -> None:
        text = entry.get_text().strip()
        self.hide()
        if text and self._on_submit:
            self._on_submit(text)

    def _on_key(self, _entry, ev) -> bool:
        if ev.keyval == Gdk.KEY_Escape:
            self.hide()
            return True
        return False
