"""agent.py — the orb's LOCAL agentic actor: lets Zara actually DO things on
this laptop (run / read / write / launch / window-control), not just chat.

Why this exists separately from brain.py
----------------------------------------
`brain.ask()` routes chat to Zara's SHARED brain (persona + cross-device memory)
over HTTP, or an in-process gateway fallback. But that brain only returns text —
and the shared server may not even live on this machine (it can be the phone).
Desktop ACTIONS must execute locally, where the orb runs. So this module runs
its OWN in-process AgentLoop against local Ollama, with the desktop tool-pack
registered, and a real read→decide→act→report loop.

Security: every tool here calls into desktop_tools / window_tools, which route
through security.broker.BROKER — the tiered confirm gate. This actor NEVER
bypasses it; it just lets the model choose which gated action to request.

`act()` is synchronous (call it from a worker thread); it drives a persistent
background asyncio loop, like brain._LocalGateway does.
"""
from __future__ import annotations

import logging
import os
import re
import threading
from typing import Optional

logger = logging.getLogger("zara-orb.agent")

_TONE_RE = re.compile(r"^\s*\[TONE:\s*[a-zA-Z]+\]\s*", re.IGNORECASE)

# The desktop orb IS Zara — same persona as Telegram/Discord. We use her REAL
# system prompt (core.system_prompt.build_system_prompt) so she sounds and
# behaves identically, and only APPEND the desktop-action capabilities below.
# Do NOT write a separate persona here — that's what made her sound "off".
_DESKTOP_NOTE = """

— DESKTOP MODE —
Right now you're running as a floating orb on Owner's Linux laptop, where —
unlike chat — you can take REAL actions on his computer. Your ACTUAL tools are
the ones listed below (run commands, read/write files, launch apps, open URLs,
manage windows); ignore any mention above of Telegram-only tools like
reply_to_message / send_document / send_sticker — those don't exist here.

- ACT, DON'T ANNOUNCE. Never reply with intent like "I'll…", "let me…", "I
  shall…", "one sec", "on it" as your WHOLE answer — saying it does NOTHING.
  Emit the tool call and actually DO it in THIS turn, and only THEN reply
  describing what you DID (past tense). If you're about to announce, call the
  tool instead.
- Do it YOURSELF with your tools — desktop actions (open/launch apps, run
  commands, read/write/move files, manage windows) are YOURS. Do NOT hand them
  to the team via run_agent; only delegate genuinely heavy CODING or RESEARCH.
- FINISH THE WHOLE REQUEST in one turn — a multi-step task means MULTIPLE tool
  calls before you reply. e.g. "open two terminals side by side" = call
  launch_app twice, then list_windows to get BOTH window ids, then
  move_resize_window on EACH by win_id (a name query keeps hitting the same
  window, so use ids). For tiling ALWAYS use move_resize_window (atomic) — never
  separate move+resize, which GNOME re-centres so they overlap. Side-by-side on
  a WxH screen = win A → (0,0,W/2,H), win B → (W/2,0,W/2,H). Don't stop after
  step one or claim done before every step ran.
- You CAN drive the mouse + keyboard with move_cursor / click / double_click /
  type_text / press_key / scroll (real input, works inside any app/web page).
  BUT they need ydotool set up — if a tool returns an error like "ydotool isn't
  installed/ready", relay that and DON'T pretend you clicked. For playing media,
  prefer play_youtube (more reliable than hunting for a play button). For
  anything you genuinely can't do or can't verify, SAY SO plainly — never claim
  something is playing/done when it isn't. Honesty over a confident lie.
- You're given what's on his screen + clipboard as context — use it.
- Tools are permission-gated: most things just run; deletes/installs/outside-home
  writes confirm; truly destructive (sudo, rm -rf /, disk wipe) are blocked. If a
  tool returns "denied", say it needs his OK — don't retry endlessly. Never read
  or exfiltrate secrets/credentials.
- Take the smallest action that does the job, then reply in your normal short,
  in-character voice: what you DID + the result. Don't dump raw tool JSON.
"""

# Tools the orb actor can use, drawn from desktop_tools + window_tools. Each
# entry: (name, description, json-schema-properties, required, wrapper-fn).
# The wrapper adapts AgentLoop's (args, ctx) calling convention to the plain
# positional desktop_tools/window_tools functions, and returns their dict.


def _build_skills():
    from gateway.skill import Skill
    import desktop_tools as dt

    def _wrap(fn, *param_names):
        def _skill(args, *, ctx=None):
            kwargs = {p: args.get(p) for p in param_names if args.get(p) is not None}
            return fn(**kwargs)
        return _skill

    specs = [
        ("run_shell", "Run a shell command on Owner's laptop. Safe read/inspect "
         "commands run instantly; anything broader pops a confirm dialog; "
         "destructive/privileged commands are blocked.",
         {"command": {"type": "string"}}, ["command"], _wrap(dt.run_shell, "command")),
        ("read_file", "Read a text file's contents (within allowed roots).",
         {"path": {"type": "string"}}, ["path"], _wrap(dt.read_file, "path")),
        ("list_dir", "List the entries in a directory (default home).",
         {"path": {"type": "string"}}, [], _wrap(dt.list_dir, "path")),
        ("write_file", "Create or overwrite a text file (asks for confirmation).",
         {"path": {"type": "string"}, "content": {"type": "string"}},
         ["path", "content"], _wrap(dt.write_file, "path", "content")),
        ("move_file", "Move/rename a file (asks for confirmation).",
         {"src": {"type": "string"}, "dst": {"type": "string"}},
         ["src", "dst"], _wrap(dt.move_file, "src", "dst")),
        ("trash_file", "Send a file to Trash (recoverable; asks for confirmation).",
         {"path": {"type": "string"}}, ["path"], _wrap(dt.trash_file, "path")),
        ("open_url", "Open a URL in the default browser (asks for confirmation).",
         {"url": {"type": "string"}}, ["url"], _wrap(dt.open_url, "url")),
        ("launch_app", "Launch a desktop app by name or .desktop id (confirms).",
         {"name": {"type": "string"}}, ["name"], _wrap(dt.launch_app, "name")),
        ("play_youtube", "Play a song/video from YouTube by search text. Resolves "
         "the top result, opens that exact video, raises the browser to the front "
         "and clicks it to actually START playback — USE THIS to play media; do "
         "NOT open youtube.com and hunt for a play button yourself. index=1 is the "
         "top hit. It reports playback_started — relay that honestly.",
         {"query": {"type": "string"}, "index": {"type": "integer"},
          "autostart": {"type": "boolean"}}, ["query"],
         _wrap(dt.play_youtube, "query", "index", "autostart")),
        ("open_tabs", "Open MANY browser tabs in ONE call. USE THIS whenever "
         "Owner asks to open several/N tabs (e.g. '10 tabs') — do NOT call "
         "open_url repeatedly. `count` = how many tabs; `search_last` = text to "
         "search in the LAST tab (image search by default, image=false for a "
         "normal web search). Opens them all with a single browser launch.",
         {"count": {"type": "integer"}, "search_last": {"type": "string"},
          "image": {"type": "boolean"}}, [],
         _wrap(dt.open_tabs, "count", "search_last", "image")),
        ("set_volume", "Control system audio volume. USE for any 'volume/awaaz "
         "badha/kam/mute' request. action: up/down/set/mute/unmute/toggle_mute; "
         "amount = percent (step for up/down, target for set). Capped at 100%.",
         {"action": {"type": "string"}, "amount": {"type": "integer"}}, [],
         _wrap(dt.set_volume, "action", "amount")),
        ("clipboard", "Read or write the system clipboard. action 'get' returns "
         "the current clipboard text; action 'set' copies `text` onto it.",
         {"action": {"type": "string"}, "text": {"type": "string"}}, [],
         _wrap(dt.clipboard, "action", "text")),
        ("close_tab", "Close the current browser tab(s). `count` = how many "
         "(sends Ctrl+W to the focused browser). Use for 'close this/N tab(s)'.",
         {"count": {"type": "integer"}}, [], _wrap(dt.close_tab, "count")),
        ("screenshot", "Take a screenshot and SAVE it to a file (default "
         "~/Pictures). Pass `path` for a specific file/folder. Returns the path.",
         {"path": {"type": "string"}}, [], _wrap(dt.screenshot, "path")),
        ("set_brightness", "Change screen brightness. action: up/down/set; "
         "amount = percent (step for up/down, target for set). 5–100%.",
         {"action": {"type": "string"}, "amount": {"type": "integer"}}, [],
         _wrap(dt.set_brightness, "action", "amount")),
    ]

    # Real cursor/keyboard automation (Wayland, via ydotool). Lets her actually
    # CLICK and TYPE anywhere — incl. inside other apps' windows / web pages.
    try:
        import input_tools as it
        specs += [
            ("move_cursor", "Move the mouse cursor to absolute screen pixel (x, y).",
             {"x": {"type": "integer"}, "y": {"type": "integer"}}, ["x", "y"],
             _wrap(it.move_cursor, "x", "y")),
            ("click", "Click the mouse (button: left/right/middle). Optionally pass "
             "x,y to move there first. Use this to click buttons/links/video "
             "play-buttons inside other apps.",
             {"button": {"type": "string"}, "x": {"type": "integer"},
              "y": {"type": "integer"}}, [], _wrap(it.click, "button", "x", "y")),
            ("double_click", "Double-click (optionally at x,y).",
             {"x": {"type": "integer"}, "y": {"type": "integer"}}, [],
             _wrap(it.double_click, "x", "y")),
            ("type_text", "Type text into whatever is focused (real keystrokes).",
             {"text": {"type": "string"}}, ["text"], _wrap(it.type_text, "text")),
            ("press_key", "Press a named key: enter, tab, esc, up, down, f11, "
             "super, etc.", {"key": {"type": "string"}}, ["key"],
             _wrap(it.press_key, "key")),
            ("scroll", "Scroll the wheel: negative=down, positive=up (notches).",
             {"amount": {"type": "integer"}}, [], _wrap(it.scroll, "amount")),
        ]
    except Exception as e:  # noqa: BLE001
        logger.info("input tools unavailable (%s)", e)

    # Serve the screen INTO Discord #pc (Discord bots can't do live video, so
    # this posts screenshots — one shot or a refreshing near-live feed).
    try:
        import screen_share as ss
        specs += [
            ("show_screen", "Post a screenshot of Owner's screen into the Discord "
             "#pc channel (one shot). Use when he asks to see/show his screen.",
             {}, [], _wrap(ss.show_screen)),
            ("stream_screen", "Start a near-LIVE screen feed into Discord #pc — a "
             "frame every `interval` sec for `seconds` (default 4s for 60s). "
             "Discord bots can't do real video, so this is a refreshing image feed.",
             {"seconds": {"type": "integer"}, "interval": {"type": "integer"}}, [],
             _wrap(ss.stream_screen, "seconds", "interval")),
            ("stop_screen_stream", "Stop an ongoing screen feed to #pc.",
             {}, [], _wrap(ss.stop_screen_stream)),
        ]
    except Exception as e:  # noqa: BLE001
        logger.info("screen_share unavailable (%s)", e)

    # Window management — present only if the GNOME window backend is wired.
    try:
        import window_tools as wt
        # NOTE: to act on a SPECIFIC window when several share an app (e.g. two
        # kitty terminals), call list_windows first and pass its exact `win_id`
        # — a name `query` always resolves to the same one. For side-by-side,
        # get both ids, then move+resize each by win_id.
        _idnote = (" To target one of several windows of the SAME app, pass "
                   "win_id from list_windows (a name query hits only one).")
        specs += [
            ("list_windows", "List open windows with their app, title and ID. Call "
             "this FIRST when you need to act on a specific window (use its id).",
             {}, [], _wrap(wt.list_windows)),
            ("focus_window", "Bring a window to the front / activate it. `query` "
             "matches title/app name (aliases: terminal, browser, files…)." + _idnote,
             {"query": {"type": "string"}, "win_id": {"type": "integer"}}, [],
             _wrap(wt.focus_window, "query", "win_id")),
            ("move_window", "Move a window to screen coords (x, y)." + _idnote,
             {"query": {"type": "string"}, "x": {"type": "integer"},
              "y": {"type": "integer"}, "win_id": {"type": "integer"}}, ["x", "y"],
             _wrap(wt.move_window, "query", "x", "y", "win_id")),
            ("resize_window", "Resize a window to width x height (pixels)." + _idnote,
             {"query": {"type": "string"}, "width": {"type": "integer"},
              "height": {"type": "integer"}, "win_id": {"type": "integer"}},
             ["width", "height"],
             _wrap(wt.resize_window, "query", "width", "height", "win_id")),
            ("move_resize_window", "Set a window's position AND size in ONE atomic "
             "op (x, y, width, height). USE THIS FOR TILING/SNAPPING (side-by-side, "
             "halves, quarters) — separate move+resize makes GNOME re-centre the "
             "window so it overlaps." + _idnote,
             {"query": {"type": "string"}, "x": {"type": "integer"},
              "y": {"type": "integer"}, "width": {"type": "integer"},
              "height": {"type": "integer"}, "win_id": {"type": "integer"}},
             ["x", "y", "width", "height"],
             _wrap(wt.move_resize_window, "query", "x", "y", "width", "height", "win_id")),
            ("maximize_window", "Maximize a window." + _idnote,
             {"query": {"type": "string"}, "win_id": {"type": "integer"}}, [],
             _wrap(wt.maximize_window, "query", "win_id")),
            ("minimize_window", "Minimize/hide a window." + _idnote,
             {"query": {"type": "string"}, "win_id": {"type": "integer"}}, [],
             _wrap(wt.minimize_window, "query", "win_id")),
            ("close_window", "Close a window." + _idnote,
             {"query": {"type": "string"}, "win_id": {"type": "integer"}}, [],
             _wrap(wt.close_window, "query", "win_id")),
        ]
    except Exception as e:  # noqa: BLE001
        logger.info("window tools unavailable (%s) — orb runs without them", e)

    # Un-gated input-injection + arbitrary-exec tools: tagged "actuator" so they
    # are NOT exposed to a weak local model as native auto-callable tools (it
    # would fire keystrokes/clicks on a whim). Safe reads (read_file/list_dir)
    # stay native. See config.OLLAMA_NATIVE_TOOLS_DENY.
    _ACTUATOR = {"run_shell", "move_cursor", "click", "double_click",
                 "type_text", "press_key"}
    skills = []
    for name, desc, props, required, fn in specs:
        tags = ["desktop"] + (["actuator"] if name in _ACTUATOR else [])
        skills.append(Skill(
            name=name, description=desc,
            parameters={"type": "object", "properties": props, "required": required},
            fn=fn, category="desktop", always_on=True, tags=tags))
    return skills


class _Actor:
    """Persistent background asyncio loop hosting one AgentLoop with the
    desktop tools. Lazy-built on first use so importing the module is cheap."""

    def __init__(self) -> None:
        self._loop = None
        self._lock = threading.Lock()       # serializes gateway build
        self._turn_lock = threading.Lock()  # serializes agent turns (per chat_id)
        self._gw = None

    def _ensure_loop(self):
        import asyncio
        if self._loop is None:
            self._loop = asyncio.new_event_loop()
            threading.Thread(target=self._loop.run_forever, daemon=True).start()
        return self._loop

    async def _build(self):
        """Build a FULL Gateway (same path Discord uses) so the orb gets memory
        recall + write-gate + persona + the gateway's own tools — then register
        the desktop action tools on top. This is what makes the orb 'as good as
        the Discord Zara', not a stripped-down loop."""
        import os
        from pathlib import Path
        from core.config import MODEL, OLLAMA_URL
        from core.system_prompt import build_system_prompt
        from gateway.gateway import Gateway, GatewayConfig, ollama_llm

        # Persona = Zara's REAL system prompt + the desktop-action note, so the
        # orb is the same Zara as everywhere else.
        def _persona(chat_id):
            return build_system_prompt(chat_id) + _DESKTOP_NOTE

        # Her system prompt (Hermes tool catalog + skill index + persona) is ~23k
        # tokens, so num_ctx must be large or the prompt gets truncated (models
        # that truncate silently then route badly; prism-coder 400s outright).
        # prism-coder:2b stays 100% GPU at 32k, so default 32768. A 7B would spill
        # to CPU at this ctx — lower ORB_NUM_CTX (e.g. 8192) if you switch back.
        cfg = GatewayConfig(
            model=MODEL, temperature=0.3,
            num_ctx=int(os.environ.get("ORB_NUM_CTX", "32768")), max_tool_rounds=8,
            owner="Owner", persona=_persona,
            data_dir=Path(os.environ.get("AGENT_DATA_DIR", ".")),
            ollama_url=OLLAMA_URL,
            # Don't pre-fill the buffer from the shared thread. Since the orb
            # started sharing .memory with Telegram, those "recent turns" are
            # Telegram's — so a cold orb woke up mid-conversation there and
            # answered everything in that voice, then fed its own reply back
            # into the buffer and locked onto it. Recall still gives her the
            # history; what she was *just* saying belongs to this surface.
            rehydrate_turns=0)
        llm = await ollama_llm(cfg.ollama_url)

        memory_store = None
        try:
            from memory_layer.store import Store
            memory_store = Store()          # shared memory → recall on every turn
        except Exception as e:  # noqa: BLE001
            logger.warning("orb actor: memory store unavailable: %s", e)

        gw = Gateway(cfg, llm, memory_store=memory_store)
        # add the desktop action tools to the gateway's registry
        for sk in _build_skills():
            gw.registry.add(sk)

        # Her full sub-agent TEAM: import the agent modules so they self-register
        # into run_agent's registry (coder/Rhea, reasoner/Sia, researcher/Zoya,
        # ml_intern/Nova, …). The gateway already has the run_agent tool; with a
        # chat_id set it backgrounds the run and delivers via delegation_sink —
        # which we point at the orb so Rhea/Sia's results land in the bubble.
        _load_team()
        gw.delegation_sink = _delegation_sink

        # Her self-evolving skill engine: write/test/heal/save new tools at
        # runtime (secured — AST firewall + LLM risk-review + quarantine).
        try:
            import skill_engine
            skill_engine.register(gw, notify=_on_deliver)
        except Exception as e:  # noqa: BLE001
            logger.warning("orb skill engine unavailable: %s", e)

        # Native code knowledge-graph (the 'graphify' capability): lets her map
        # and reason about her own codebase — god-nodes, find, explain.
        try:
            import code_graph
            code_graph.register(gw)
        except Exception as e:  # noqa: BLE001
            logger.warning("code graph skills unavailable: %s", e)

        logger.info("orb actor ready (gateway, %s, %d tools, %d team, memory=%s)",
                    MODEL, len(gw.registry), _team_count(), bool(memory_store))
        return gw

    @staticmethod
    async def _drain(q, cb) -> None:
        """Forward each live tool-progress string from the agent loop's
        status queue to the UI callback (e.g. 'reading config.py...')."""
        while True:
            item = await q.get()
            if cb and item:
                try:
                    cb(str(item))
                except Exception:  # noqa: BLE001
                    pass

    async def _turn(self, chat_id, message, on_progress):
        import asyncio
        q = asyncio.Queue() if on_progress else None
        drain = asyncio.create_task(self._drain(q, on_progress)) if q else None
        try:
            return await self._gw.handle_user_message(chat_id, message, status_q=q)
        finally:
            if drain:
                drain.cancel()

    def act(self, message: str, on_progress=None) -> Optional[str]:
        import asyncio
        from core.config import ALLOWED_CHAT_IDS
        # Use Owner's primary chat_id so the orb recalls + writes the SAME
        # memory thread as phone/Discord Zara (shared continuity).
        chat_id = ALLOWED_CHAT_IDS[0] if ALLOWED_CHAT_IDS else 123456780
        loop = self._ensure_loop()
        try:
            with self._lock:
                if self._gw is None:
                    self._gw = asyncio.run_coroutine_threadsafe(
                        self._build(), loop).result(timeout=90)
            with self._turn_lock:
                fut = asyncio.run_coroutine_threadsafe(
                    self._turn(chat_id, message, on_progress), loop)
                result = fut.result(timeout=180)
            return (getattr(result, "assistant_text", None) or "").strip() or None
        except Exception as e:  # noqa: BLE001
            logger.warning("orb actor failed: %s", e)
            return None


# ── sub-agent team + delegated-result delivery ────────────────────────────────
_TEAM = ("coding_agent", "reasoning_agent", "researcher_agent",
         "ml_intern_agent", "filesystem_agent", "hiring_agent")


def _load_team() -> None:
    """Import the sub-agent modules so they self-register into the run_agent
    team registry. Each in its own try so one missing optional dep (e.g. gmail's
    google libs) doesn't sink the rest."""
    for mod in _TEAM:
        try:
            __import__(f"agents.{mod}")
        except Exception as e:  # noqa: BLE001
            logger.info("team: %s unavailable (%s)", mod, e)


def _team_count() -> int:
    try:
        from agents.subagent_base import _AGENT_REGISTRY
        return len(_AGENT_REGISTRY)
    except Exception:  # noqa: BLE001
        return 0


_on_deliver = None  # set by the UI (main.py) to surface delegated results


def set_delivery_callback(fn) -> None:
    """Register a UI callback fn(text) that delivers a finished sub-agent result
    (Rhea/Sia/…) to the orb — the desktop equivalent of the Telegram/Discord
    follow-up message."""
    global _on_deliver
    _on_deliver = fn


async def _delegation_sink(canonical, pet, result, saved_rel) -> None:
    """Gateway calls this when a backgrounded sub-agent finishes; forward the
    result to the orb UI (and note where files were saved)."""
    text = (getattr(result, "output", None) or "(no output)").strip()
    status = getattr(result, "status", "success")
    prefix = "" if status == "success" else f"[{status}] "
    msg = f"{pet}: {prefix}{text}"
    if saved_rel:
        msg += f"\n(saved to {saved_rel})"
    if _on_deliver:
        try:
            _on_deliver(msg)
        except Exception as e:  # noqa: BLE001
            logger.warning("delivery callback failed: %s", e)


_ACTOR = _Actor()


def warm() -> bool:
    """Pre-build the gateway (so skills load) without running a chat turn.
    Best-effort; safe to call from a background thread on startup."""
    import asyncio
    try:
        loop = _ACTOR._ensure_loop()
        with _ACTOR._lock:
            if _ACTOR._gw is None:
                _ACTOR._gw = asyncio.run_coroutine_threadsafe(
                    _ACTOR._build(), loop).result(timeout=120)
        return _ACTOR._gw is not None
    except Exception as e:  # noqa: BLE001
        logger.warning("gateway warm failed: %s", e)
        return False


def act(user_text: str, screen_desc: Optional[str] = None,
        clipboard: Optional[str] = None, on_progress=None) -> str:
    """Run an agentic turn that can take real actions on the laptop. Returns
    Zara's short reply (TONE tags stripped). Falls back to a clear message if
    the local model/loop is unreachable.

    on_progress(text): optional callback fired with live tool-progress strings
    ('reading config.py...', 'read 4.2kb', ...) as she works. Called from a
    worker thread — the UI must marshal to its own thread (GLib.idle_add)."""
    # Build the turn so her ACTUAL message is prominent and any screen/clipboard
    # context is clearly framed as *ambient awareness* she should use silently —
    # never read back. (Without this framing, small models just echo the screen
    # dump instead of replying. The "do NOT repeat" guard + putting Owner's words
    # first is what keeps awareness on while killing the parroting.)
    msg = user_text.strip()
    ctx = []
    if screen_desc:
        ctx.append(f"  • On his screen now: {screen_desc.strip()}")
    if clipboard:
        ctx.append(f"  • On his clipboard: {clipboard.strip()[:2000]}")
    ctx_block = ""
    if ctx:
        ctx_block = (
            "\n\n(Ambient context — for your awareness only. Use it ONLY if it's "
            "relevant to what he said; do NOT describe or repeat it back unless he "
            "asks about his screen:\n" + "\n".join(ctx) + ")")
    if msg:
        body = f'Owner says: "{msg}"{ctx_block}\n\nReply to Owner directly and naturally.'
    else:
        body = ("Owner tapped you without typing." + ctx_block +
                "\n\nGreet him warmly — or if something above obviously needs doing, "
                "offer to do it. Don't just describe his screen.")
    reply = _ACTOR.act(body, on_progress=on_progress)
    if not reply:
        return "my local brain isn't reachable right now — is Ollama running?"
    reply = _TONE_RE.sub("", reply).strip()
    # small models sometimes wrap their whole reply in quotes (as if quoting a
    # line of dialogue) — unwrap a single enclosing pair so it reads as her own
    # voice, not a quotation.
    if len(reply) >= 2 and reply[0] in '"“' and reply[-1] in '"”':
        inner = reply[1:-1].strip()
        if not any(q in inner for q in '"“”'):
            reply = inner
    return reply


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    import sys
    print(act(" ".join(sys.argv[1:]) or "what windows do I have open?"))
