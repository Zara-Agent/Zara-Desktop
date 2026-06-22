"""main.py — Zara Desktop Orb entrypoint (integrated).

Wires the pieces:
  - watcher  : always-on screen awareness (periodic capture + vision cache)
  - brain    : screen-aware, in-persona reply via Zara's real brain + memory
  - voice_out: speaks the reply (edge-tts), alongside the speech bubble
  - broker   : the permission gate for any computer action (confirm dialog here)
  - orb/pet_window/bubble: the floating animated UI

Flow: left-click -> "listening" -> (worker thread) grab cached screen desc +
brain.ask -> back on the GTK thread show bubble + speak + "talking" -> idle.
Right-click -> Pause freezes the watcher AND the broker (privacy / panic).

Run via run.sh (sets GDK_BACKEND=x11, PYTHONPATH, and the desktop data dirs).
"""
from __future__ import annotations

import logging
import os
import signal
import sys
import threading

# X11 backend (XWayland) so keep-above / self-positioning work on GNOME.
os.environ.setdefault("GDK_BACKEND", "x11")
# Desktop-safe data dirs if run.sh didn't set them (avoids Termux paths).
_zh = os.path.expanduser(os.environ.get("ZARA_ORB_HOME", "~/.zara-orb"))
os.environ.setdefault("AGENT_DATA_DIR", f"{_zh}/agent_data")
os.environ.setdefault("AGENT_MEMORY_DIR", f"{_zh}/zara_memory")
os.environ.setdefault("AGENT_SKILLS_DIR", f"{_zh}/agent_skills")
os.environ.setdefault("VOICE_DIR", f"{_zh}/voice")
os.makedirs(_zh, exist_ok=True)

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib  # noqa: E402

from pet_window import PetWindow  # noqa: E402
from bubble import Bubble  # noqa: E402
from chat_panel import ChatPanel  # noqa: E402
from security.broker import BROKER  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("zara-orb")

ORB_SIZE = 150


class App:
    def __init__(self) -> None:
        self.busy = False
        self.bubble = Bubble()
        self.chat = ChatPanel(on_submit=self.on_chat_submit, on_mic=self.on_mic)
        self.win = PetWindow(
            on_click=self.on_click, on_quit=self.on_quit,
            on_toggle_pause=self.on_toggle_pause, size=ORB_SIZE)

        # the permission broker asks the user through our GTK dialog
        BROKER.set_confirm_handler(self._confirm_dialog)

        # always-on screen awareness (lazy import so the UI still loads if a
        # dependency is missing)
        self.watcher = None
        try:
            import watcher as _w
            self.watcher = _w.Watcher(interval=30)
            if not self.watcher.start():
                logger.warning("screen awareness unavailable")
                self.watcher = None
        except Exception as e:  # noqa: BLE001
            logger.warning("watcher init failed: %s", e)

        # Let screen_share reuse the watcher's ScreenCast session (so serving
        # the screen to Discord #pc doesn't open a 2nd capture / re-prompt).
        try:
            import screen_share
            if self.watcher is not None:
                screen_share.set_capturer(self.watcher._cap)
        except Exception as e:  # noqa: BLE001
            logger.info("screen_share wiring skipped: %s", e)

        try:
            import voice_out
            self._voice = voice_out
        except Exception:  # noqa: BLE001
            self._voice = None

        # Register the orb as the delivery sink for her sub-agent TEAM, so when
        # Rhea/Sia/Zoya finish a backgrounded run their result pops in the orb.
        try:
            import agent as _agent_mod
            _agent_mod.set_delivery_callback(self._on_agent_result)
        except Exception:  # noqa: BLE001
            pass

        # LAN bridge: lets the phone's discord_bot drive the orb from #pc and
        # lets local orb activity mirror into #pc.
        try:
            import orb_server
            orb_server.start()
            self._bridge = orb_server
        except Exception as e:  # noqa: BLE001
            logger.warning("orb bridge unavailable: %s", e)
            self._bridge = None
        self._last_user_text = ""

        # In-app web interface: big centre orb, permissions + notifications on
        # the left, skills on the right. Served on http://localhost:8079 and
        # wired to the SAME brain / broker / skill registry as this GTK orb.
        try:
            import web_server
            if self.watcher is not None:
                web_server.set_watcher(self.watcher)   # share screen awareness
            web_server.start()
        except Exception as e:  # noqa: BLE001
            logger.warning("web UI unavailable: %s", e)

        # Daily memory summary, pushed from the desktop too (the phone also does
        # this). A one-shot kickoff ~5min after launch, then an hourly check;
        # daily_summary writes at most one summary per calendar day.
        GLib.timeout_add_seconds(300, self._kickoff_daily_summary)   # once
        GLib.timeout_add_seconds(3600, self._tick_daily_summary)     # hourly

    # ── click → chat box → think → speak ──────────────────────────────────
    def on_click(self) -> None:
        # Left-click toggles the chat panel (history + input + 🎤).
        if BROKER.paused:
            return
        x, y = self.win.position()
        self.chat.toggle(anchor=(x, y + 30))

    def on_chat_submit(self, text: str) -> None:
        """A message arrived (typed or from voice). Echo it + kick the worker."""
        text = (text or "").strip()
        if not text or self.busy or BROKER.paused:
            return
        self.busy = True
        self._last_user_text = text
        self.chat.add_message("user", text)
        self.win.set_state("listening", level=0.4)
        threading.Thread(target=self._think, args=(text,), daemon=True).start()

    # ── voice input (STT) ─────────────────────────────────────────────────
    def on_mic(self) -> None:
        if self.busy:
            return
        self.chat.set_listening(True)
        self.chat.set_status("listening…")
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self) -> None:
        try:
            import stt
            res = stt.listen(6)
        except Exception as e:  # noqa: BLE001
            res = {"status": "error", "message": str(e)}
        GLib.idle_add(self._on_heard, res)

    def _on_heard(self, res: dict) -> bool:
        self.chat.set_listening(False)
        if res.get("status") == "ok" and (res.get("text") or "").strip():
            self.on_chat_submit(res["text"])
        else:
            self.chat.set_status(res.get("message") or "didn't catch that")
        return False

    def _think(self, user_text: str = "") -> None:
        screen_desc = self.watcher.description_for_click() if self.watcher else None
        # Use the agentic ACTOR (can take real computer actions via the gated
        # tools), falling back to plain chat if the local actor is unavailable.
        try:
            import agent
            reply = agent.act(user_text, screen_desc=screen_desc,
                              on_progress=self._on_progress)
        except Exception as e:  # noqa: BLE001
            logger.warning("actor unavailable, falling back to chat: %s", e)
            import brain
            reply = brain.ask(user_text=user_text, screen_desc=screen_desc,
                              event="tapped")
        GLib.idle_add(self._respond, reply)

    # ── live progress (tool-by-tool, like the Telegram spinner) ───────────
    def _on_progress(self, text: str) -> None:
        """Called from the actor's worker thread with each tool-progress
        string. Marshal to the GTK thread to show it in the bubble."""
        GLib.idle_add(self._show_progress, text)

    def _show_progress(self, text: str) -> bool:
        # Only update while still working; the final reply replaces this.
        if self.busy and text:
            self.win.set_state("talking", level=0.5)
            if self.chat.get_visible():
                self.chat.set_status(text)
            else:
                x, y = self.win.position()
                self.bubble.say(f"…{text}", anchor=(x, y + 30), timeout_s=0)
        return False

    def _respond(self, reply: str) -> bool:
        self.win.set_state("talking", level=0.6)
        if self.chat.get_visible():
            self.chat.add_message("zara", reply)
        else:
            x, y = self.win.position()
            self.bubble.say(reply, anchor=(x, y + 30), timeout_s=10)
        if self._voice and self._voice.is_available():
            self._voice.speak_async(reply)
        # estimate talk duration from text length, then go idle
        dur = min(9000, 1500 + len(reply) * 45)
        GLib.timeout_add(dur, self._to_idle)
        self.busy = False
        # Mirror this local exchange into Discord #pc (best-effort).
        if self._bridge:
            threading.Thread(
                target=self._bridge.mirror,
                args=(self._last_user_text, reply), daemon=True).start()
        return False

    def _to_idle(self) -> bool:
        if not self.busy:
            self.win.set_state("idle")
        return False

    # ── broker confirm dialog (called from a worker thread) ───────────────
    def _confirm_dialog(self, summary: str, detail: str) -> bool:
        evt = threading.Event()
        box = {"ok": False}

        def show():
            dlg = Gtk.MessageDialog(
                transient_for=None, modal=True,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.NONE,
                text=f"Zara wants to: {summary}")
            dlg.format_secondary_text(detail)
            dlg.add_button("Deny", Gtk.ResponseType.NO)
            dlg.add_button("Allow once", Gtk.ResponseType.YES)
            dlg.add_button("Always allow", Gtk.ResponseType.APPLY)
            dlg.set_keep_above(True)
            resp = dlg.run()
            dlg.destroy()
            if resp == Gtk.ResponseType.APPLY:
                BROKER.remember(summary)
                box["ok"] = True
            else:
                box["ok"] = (resp == Gtk.ResponseType.YES)
            evt.set()
            return False

        GLib.idle_add(show)
        evt.wait(timeout=120)
        return box["ok"]

    # ── sub-agent result delivery (Rhea/Sia/… finished a background run) ───
    def _on_agent_result(self, text: str) -> None:
        """Called from the actor's worker thread when a delegated agent finishes."""
        GLib.idle_add(self._deliver_followup, text)

    def _deliver_followup(self, text: str) -> bool:
        # A follow-up (not the main turn) — show + speak without touching busy.
        self.win.set_state("talking", level=0.6)
        if self.chat.get_visible():
            self.chat.add_message("zara", text)
        else:
            x, y = self.win.position()
            self.bubble.say(text, anchor=(x, y + 30), timeout_s=16)
        if self._voice and self._voice.is_available():
            self._voice.speak_async(text)
        GLib.timeout_add(min(14000, 1500 + len(text) * 45), self._to_idle)
        return False

    # ── daily memory summary (desktop side) ───────────────────────────────
    def _kickoff_daily_summary(self) -> bool:
        self._tick_daily_summary()
        return False  # one-shot

    def _tick_daily_summary(self) -> bool:
        def work():
            try:
                import daily_summary
                logger.info("daily summary: %s", daily_summary.push_daily_summary())
            except Exception as e:  # noqa: BLE001
                logger.warning("daily summary tick failed: %s", e)
        threading.Thread(target=work, daemon=True).start()
        return True  # keep the hourly timer alive

    # ── pause / panic ─────────────────────────────────────────────────────
    def on_toggle_pause(self, paused: bool) -> None:
        if self.watcher:
            self.watcher.pause() if paused else self.watcher.resume()
        BROKER.pause() if paused else BROKER.resume()
        logger.info("orb %s", "paused" if paused else "resumed")

    def on_quit(self) -> None:
        if self.watcher:
            self.watcher.stop()

    def run(self) -> None:
        self.win.show_all()
        Gtk.main()


def main() -> int:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    App().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
