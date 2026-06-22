"""chat_panel.py — a minimal chat overlay for the orb.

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
"""
from __future__ import annotations

from typing import Callable, Optional

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Pango  # noqa: E402

_W, _H = 440, 420

_CSS = b"""
/* The window + transcript are fully transparent: only TEXT shows. */
.zara-overlay     { background: transparent; }
.zara-log         { background: transparent; }
.zara-log text    { background: transparent; }
/* Plain text, just two tones. Soft shadow makes it readable on any wallpaper. */
.zara-log         { color: #f3f1ff; font-size: 14px;
                    text-shadow: 0 1px 3px rgba(0,0,0,0.9); }
/* The one piece of chrome: the input field. */
.zara-entry       { background: rgba(18,18,28,0.82); color: #f4f2ff;
                    caret-color: #b9a8ff; font-size: 14px;
                    border: 1px solid rgba(150,130,255,0.55);
                    border-radius: 13px; padding: 10px 14px; }
.zara-entry:focus { border-color: rgba(180,160,255,0.95);
                    background: rgba(22,22,34,0.92); }
.zara-entry.listening { border-color: rgba(235,90,90,0.95); }
"""


class ChatPanel(Gtk.Window):
    def __init__(self, on_submit: Callable[[str], None],
                 on_mic: Optional[Callable[[], None]] = None) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._on_submit = on_submit
        self._on_mic = on_mic

        self.set_decorated(False)
        self.set_app_paintable(True)
        self.set_resizable(False)
        self.set_keep_above(True)
        self.set_skip_taskbar_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_default_size(_W, _H)

        screen = self.get_screen()
        vis = screen.get_rgba_visual()
        if vis is not None:
            self.set_visual(vis)
        prov = Gtk.CssProvider()
        prov.load_from_data(_CSS)
        Gtk.StyleContext.add_provider_for_screen(
            screen, prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.get_style_context().add_class("zara-overlay")
        root.set_margin_top(8)
        root.set_margin_bottom(10)
        root.set_margin_start(10)
        root.set_margin_end(10)
        self.add(root)

        # ── transcript: plain text, transparent, newest at the bottom ─────────
        self._scroll = Gtk.ScrolledWindow()
        self._scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._scroll.set_vexpand(True)
        self._scroll.set_overlay_scrolling(True)
        self._view = Gtk.TextView()
        self._view.set_editable(False)
        self._view.set_cursor_visible(False)
        self._view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._view.set_left_margin(2)
        self._view.set_right_margin(2)
        self._view.get_style_context().add_class("zara-log")
        self._buf = self._view.get_buffer()
        # text tags: your line LEFT, her line RIGHT (opposite sides), plus the
        # transient status line. Distinguished by side + a subtle colour.
        self._buf.create_tag("you", foreground="#b9aef0",
                             justification=Gtk.Justification.RIGHT)
        self._buf.create_tag("zara", foreground="#f3f1ff",
                             justification=Gtk.Justification.LEFT)
        self._buf.create_tag("status", foreground="#8c83c2",
                             style=Pango.Style.ITALIC,
                             justification=Gtk.Justification.LEFT)
        self._status_mark = None
        self._scroll.add(self._view)
        root.pack_start(self._scroll, True, True, 0)

        # ── the single input field (with an inline 🎤) ────────────────────────
        self._entry = Gtk.Entry()
        self._entry.set_placeholder_text("Message Zara…   (Enter to send)")
        self._entry.get_style_context().add_class("zara-entry")
        self._entry.set_icon_from_icon_name(
            Gtk.EntryIconPosition.SECONDARY, "audio-input-microphone-symbolic")
        self._entry.set_icon_tooltip_text(
            Gtk.EntryIconPosition.SECONDARY, "Voice input")
        self._entry.connect("icon-press", self._on_icon)
        self._entry.connect("activate", self._submit)
        self._entry.connect("key-press-event", self._on_key)
        root.pack_start(self._entry, False, False, 0)

    # ── public ────────────────────────────────────────────────────────────
    def toggle(self, anchor: tuple[int, int]) -> None:
        if self.get_visible():
            self.hide()
        else:
            self.open(anchor)

    def open(self, anchor: tuple[int, int]) -> None:
        ax, ay = anchor
        x = max(10, ax - _W - 12)
        y = max(10, ay - _H + 60)
        self.move(int(x), int(y))
        self.show_all()
        self.present()
        GLib.idle_add(self._entry.grab_focus)

    def add_message(self, role: str, text: str) -> None:
        self.clear_status()
        if not text:
            return
        tag = "you" if role == "user" else "zara"
        end = self._buf.get_end_iter()
        if self._buf.get_char_count():
            self._buf.insert(end, "\n")
        # apply the justification tag across the whole line so your text sits on
        # the left and Zara's on the right (opposite sides)
        end = self._buf.get_end_iter()
        self._buf.insert_with_tags_by_name(end, text, tag)
        self._scroll_to_bottom()

    def set_status(self, text: str) -> None:
        # one live "…doing X" line at the bottom; replaced as work progresses
        self.clear_status()
        if not text:
            return
        end = self._buf.get_end_iter()
        if self._buf.get_char_count():
            self._buf.insert(end, "\n")
        start_off = self._buf.get_end_iter().get_offset()
        end = self._buf.get_end_iter()
        self._buf.insert_with_tags_by_name(end, f"…{text}", "status")
        # mark the start of the status line so we can delete just it later
        self._status_mark = self._buf.create_mark(
            None, self._buf.get_iter_at_offset(start_off), True)
        self._scroll_to_bottom()

    def clear_status(self) -> None:
        if self._status_mark is None:
            return
        start = self._buf.get_iter_at_mark(self._status_mark)
        # also swallow the preceding newline, if any
        if start.get_offset() > 0:
            prev = self._buf.get_iter_at_offset(start.get_offset() - 1)
            if prev.get_char() == "\n":
                start = prev
        self._buf.delete(start, self._buf.get_end_iter())
        self._buf.delete_mark(self._status_mark)
        self._status_mark = None

    def set_listening(self, on: bool) -> None:
        ctx = self._entry.get_style_context()
        (ctx.add_class if on else ctx.remove_class)("listening")
        self._entry.set_placeholder_text(
            "listening…" if on else "Message Zara…   (Enter to send)")

    # ── internals ─────────────────────────────────────────────────────────
    def _on_icon(self, _entry, _pos, _ev) -> None:
        if self._on_mic:
            self._on_mic()

    def _submit(self, *_a) -> None:
        text = self._entry.get_text().strip()
        if not text:
            return
        self._entry.set_text("")
        # main echoes the user line so typed + voice render identically
        if self._on_submit:
            self._on_submit(text)

    def _on_key(self, _e, ev) -> bool:
        if ev.keyval == Gdk.KEY_Escape:
            self.hide()
            return True
        return False

    def _scroll_to_bottom(self) -> None:
        def go():
            adj = self._scroll.get_vadjustment()
            if adj:
                adj.set_value(adj.get_upper())
            return False
        GLib.idle_add(go)
