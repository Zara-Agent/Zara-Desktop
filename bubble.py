"""bubble.py — Zara's speech bubble.

A frameless, transparent, always-on-top window that draws a rounded speech
bubble with a tail and word-wrapped text, positioned next to the orb. It
auto-sizes to the text and fades out after a timeout.

    bubble = Bubble()
    bubble.say("hey, what are you working on?", anchor=(x, y))

Phase 1 uses it for canned text; later phases feed it real replies and the
Allow/Deny confirm UI hangs off the same window class.
"""
from __future__ import annotations

import math
from typing import Optional

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gtk, Gdk, GLib, Pango, PangoCairo  # noqa: E402

_MAX_W = 320
_PAD = 16
_RADIUS = 16
_FONT = "Sans 12"
_BG = (0.10, 0.10, 0.16, 0.94)
_FG = (0.96, 0.96, 1.0)


class Bubble(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._text = ""
        self._timer: Optional[int] = None

        self.set_decorated(False)
        self.set_app_paintable(True)
        self.set_resizable(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_accept_focus(False)
        self.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        screen = self.get_screen()
        vis = screen.get_rgba_visual()
        if vis is not None:
            self.set_visual(vis)

        self._area = Gtk.DrawingArea()
        self.add(self._area)
        self._area.connect("draw", self._on_draw)

    # ── public API ──────────────────────────────────────────────────────
    def say(self, text: str, anchor: tuple[int, int], timeout_s: float = 8.0) -> None:
        """Show `text` near `anchor` (top-right corner of the orb)."""
        self._text = text or ""
        w, h = self._measure(self._text)
        self._area.set_size_request(w, h)
        self.resize(w, h)
        ax, ay = anchor
        # place to the left of the orb, vertically centered-ish
        x = max(10, ax - w - 12)
        y = max(10, ay)
        self.move(int(x), int(y))
        self.show_all()
        self.queue_draw_all()
        if self._timer:
            GLib.source_remove(self._timer)
        if timeout_s > 0:
            self._timer = GLib.timeout_add(int(timeout_s * 1000), self._hide)

    def queue_draw_all(self) -> None:
        self._area.queue_draw()

    def _hide(self) -> bool:
        self.hide()
        self._timer = None
        return False

    # ── layout + drawing ────────────────────────────────────────────────
    def _measure(self, text: str) -> tuple[int, int]:
        layout = self._area.create_pango_layout(text)
        layout.set_font_description(Pango.FontDescription(_FONT))
        layout.set_width((_MAX_W - 2 * _PAD) * Pango.SCALE)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        tw, th = layout.get_pixel_size()
        return tw + 2 * _PAD + 14, th + 2 * _PAD  # +tail room

    def _on_draw(self, area, cr) -> bool:
        cr.set_source_rgba(0, 0, 0, 0)
        cr.set_operator(0)
        cr.paint()
        cr.set_operator(1)

        alloc = area.get_allocation()
        w, h = alloc.width, alloc.height
        bw = w - 14  # bubble body width (leave room for tail on the right)

        # rounded rect body
        _rounded_rect(cr, 0, 0, bw, h, _RADIUS)
        cr.set_source_rgba(*_BG)
        cr.fill()

        # tail pointing right toward the orb
        cr.move_to(bw - 2, h * 0.45)
        cr.line_to(bw + 12, h * 0.55)
        cr.line_to(bw - 2, h * 0.65)
        cr.close_path()
        cr.set_source_rgba(*_BG)
        cr.fill()

        # text
        layout = area.create_pango_layout(self._text)
        layout.set_font_description(Pango.FontDescription(_FONT))
        layout.set_width((bw - 2 * _PAD) * Pango.SCALE)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        cr.set_source_rgba(*_FG, 1.0)
        cr.move_to(_PAD, _PAD)
        PangoCairo.show_layout(cr, layout)
        return False


def _rounded_rect(cr, x, y, w, h, r) -> None:
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()
