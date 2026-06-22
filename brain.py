"""brain.py — route a request through Zara's actual brain (persona + memory).

Two paths, tried in order:
  1. HTTP to a running Zara server: POST {ZARA_CHAT_URL}  {"message": ...}
     -> {"reply": ...}. This is the SAME entrypoint the PWA/Telegram use
     (zara_server.api_chat_send -> gateway.handle_user_message), so replies
     share her memory across devices. Default http://localhost:8090/api/chat;
     override with ZARA_CHAT_URL (e.g. the phone's LAN IP or the public URL).
  2. In-process gateway fallback: build the gateway locally (local Ollama +
     local memory) and call handle_user_message directly, so the orb still
     talks when no server is reachable (degraded: desktop-local memory).

`ask()` is synchronous and meant to be called from a worker thread (it does
network / LLM work). It composes the screen + clipboard context with the
user's text into one message and returns Zara's reply (TONE tags stripped).
"""
from __future__ import annotations

import logging
import os
import re
import threading
from typing import Optional

logger = logging.getLogger(__name__)

CHAT_URL = os.environ.get("ZARA_CHAT_URL", "http://localhost:8090/api/chat")
_HTTP_TIMEOUT = float(os.environ.get("ZARA_CHAT_TIMEOUT", "90"))
_TONE_RE = re.compile(r"^\s*\[TONE:\s*[a-zA-Z]+\]\s*", re.IGNORECASE)


def _compose(user_text: str, screen_desc: Optional[str],
             clipboard: Optional[str], event: str) -> str:
    parts = []
    if screen_desc:
        parts.append(f"[what's on Owner's screen right now]\n{screen_desc}")
    if clipboard:
        parts.append(f"[Owner's clipboard / selected text]\n{clipboard.strip()[:2000]}")
    if user_text and user_text.strip():
        parts.append(f"Owner says: {user_text.strip()}")
    else:
        parts.append(
            f"Owner just {event} you on the desktop without typing anything. "
            f"React naturally and briefly to what he's doing on screen — one or "
            f"two lines, in character. Don't list the screen contents back to him.")
    return "\n\n".join(parts)


# ── path 1: HTTP to the Zara server ────────────────────────────────────────
def _http_ask(message: str) -> Optional[str]:
    try:
        import requests
    except Exception:  # noqa: BLE001
        return None
    try:
        r = requests.post(CHAT_URL, json={"message": message}, timeout=_HTTP_TIMEOUT)
        if r.status_code == 200:
            data = r.json()
            reply = data.get("reply") or data.get("response") or ""
            return reply or None
        logger.info("brain: server HTTP %s", r.status_code)
    except Exception as e:  # noqa: BLE001
        logger.info("brain: server unreachable (%s)", e)
    return None


# ── path 2: in-process gateway (runs its own asyncio loop on a thread) ──────
class _LocalGateway:
    def __init__(self) -> None:
        self._loop = None
        self._gw = None
        self._lock = threading.Lock()

    def _ensure_loop(self):
        import asyncio
        if self._loop is None:
            self._loop = asyncio.new_event_loop()
            t = threading.Thread(target=self._loop.run_forever, daemon=True)
            t.start()
        return self._loop

    async def _build(self):
        from pathlib import Path
        from core.config import MODEL, OLLAMA_URL
        from core.system_prompt import build_system_prompt
        from gateway.gateway import Gateway, GatewayConfig, ollama_llm
        cfg = GatewayConfig(
            model=MODEL, temperature=0.7, num_ctx=8192, max_tool_rounds=6,
            owner="Owner", persona=build_system_prompt,
            data_dir=Path(os.environ.get("AGENT_DATA_DIR", ".")),
            ollama_url=OLLAMA_URL)
        llm = await ollama_llm(cfg.ollama_url)
        memory_store = None
        try:
            from memory_layer.store import Store
            memory_store = Store()
        except Exception as e:  # noqa: BLE001
            logger.warning("brain: local memory store unavailable: %s", e)
        return Gateway(cfg, llm, memory_store=memory_store)

    def ask(self, message: str) -> Optional[str]:
        import asyncio
        from core.config import ALLOWED_CHAT_IDS
        chat_id = ALLOWED_CHAT_IDS[0] if ALLOWED_CHAT_IDS else 123456780
        loop = self._ensure_loop()
        try:
            with self._lock:
                if self._gw is None:
                    self._gw = asyncio.run_coroutine_threadsafe(
                        self._build(), loop).result(timeout=60)
            fut = asyncio.run_coroutine_threadsafe(
                self._gw.handle_user_message(chat_id, message), loop)
            result = fut.result(timeout=_HTTP_TIMEOUT)
            return getattr(result, "assistant_text", None) or None
        except Exception as e:  # noqa: BLE001
            logger.warning("brain: local gateway failed: %s", e)
            return None


_LOCAL = _LocalGateway()


# ── public API ─────────────────────────────────────────────────────────────
def ask(user_text: str = "", screen_desc: Optional[str] = None,
        clipboard: Optional[str] = None, event: str = "tapped") -> str:
    message = _compose(user_text, screen_desc, clipboard, event)
    reply = _http_ask(message)
    if reply is None:
        reply = _LOCAL.ask(message)
    if not reply:
        return "hmm, my brain's not reachable right now — is the Zara server running?"
    return _TONE_RE.sub("", reply).strip()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    import sys
    txt = " ".join(sys.argv[1:]) or ""
    print(ask(txt, screen_desc="(a code editor with a Python file open)"))
