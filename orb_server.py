"""orb_server.py — LAN HTTP bridge between the phone's discord_bot and the orb.

This is what "connects the orb to Discord": the phone is the only thing logged
into Discord, so it relays a dedicated #pc channel to THIS laptop over the LAN.

  POST /act    {"message": "...", "webhook_url": "...?"}  -> {"reply": "..."}
       Runs the orb's real brain (agent.act) on this laptop and returns her
       reply. The phone posts that reply back into #pc. (= remote-control.)
  POST /config {"webhook_url": "..."}                     -> {"ok": true}
       The phone hands us the #pc webhook URL once, up front.
  GET  /health                                            -> {"ok": true}

mirror(user_text, reply): when Owner uses the orb LOCALLY, post the exchange
into #pc via the cached webhook, so Discord mirrors local activity too.

Because BOTH the remote (/act) and local paths call the same agent.act (one
gateway, one memory), Discord-#pc and the local orb share one brain + memory.

Runs its own asyncio loop in a daemon thread; agent.act runs in an executor so
a long turn never blocks the HTTP loop.
"""
from __future__ import annotations

import asyncio
import logging
import os
import threading

logger = logging.getLogger("zara-orb.bridge")

PORT = int(os.environ.get("ORB_HTTP_PORT", "8077"))
_webhook_url = os.environ.get("ORB_PC_WEBHOOK", "")


def _set_webhook(url) -> None:
    global _webhook_url
    if url:
        _webhook_url = url


async def _act(request):
    import agent
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        data = {}
    msg = (data.get("message") or "").strip()
    _set_webhook(data.get("webhook_url"))
    if not msg:
        return _json(request, {"error": "empty message"}, status=400)
    logger.info("remote /act: %s", msg[:100])
    loop = asyncio.get_event_loop()
    reply = await loop.run_in_executor(None, lambda: agent.act(msg))
    return _json(request, {"reply": reply or "(no reply)"})


async def _config(request):
    try:
        data = await request.json()
    except Exception:  # noqa: BLE001
        data = {}
    _set_webhook(data.get("webhook_url"))
    logger.info("webhook configured: %s", bool(_webhook_url))
    return _json(request, {"ok": True})


async def _health(request):
    return _json(request, {"ok": True})


def _json(request, obj, status=200):
    from aiohttp import web
    return web.json_response(obj, status=status)


def mirror(user_text: str, reply: str) -> None:
    """Best-effort: post a local orb exchange into #pc via the cached webhook."""
    if not _webhook_url:
        return
    try:
        import requests
        body = []
        if user_text:
            body.append(f"🖥️ **Owner (orb):** {user_text}")
        if reply:
            body.append(f"**Zara:** {reply}")
        content = "\n".join(body)[:1900]
        if content:
            requests.post(_webhook_url, json={"content": content}, timeout=6)
    except Exception as e:  # noqa: BLE001
        logger.debug("mirror failed: %s", e)


def post_image(data: bytes, caption: str = "") -> bool:
    """Upload a PNG into #pc via the cached webhook (multipart). Used to serve
    the live screen into Discord."""
    if not _webhook_url or not data:
        return False
    try:
        import requests
        files = {"file": ("screen.png", data, "image/png")}
        payload = {"content": caption[:300]} if caption else {}
        r = requests.post(_webhook_url, data=payload, files=files, timeout=15)
        return r.status_code < 300
    except Exception as e:  # noqa: BLE001
        logger.debug("post_image failed: %s", e)
        return False


def webhook_ready() -> bool:
    return bool(_webhook_url)


def start() -> None:
    """Launch the HTTP bridge in a daemon thread (own asyncio loop)."""
    def run():
        try:
            from aiohttp import web
        except Exception as e:  # noqa: BLE001
            logger.warning("aiohttp missing — orb bridge disabled (%s)", e)
            return
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        app = web.Application()
        app.router.add_post("/act", _act)
        app.router.add_post("/config", _config)
        app.router.add_get("/health", _health)
        runner = web.AppRunner(app)
        loop.run_until_complete(runner.setup())
        site = web.TCPSite(runner, "0.0.0.0", PORT)
        try:
            loop.run_until_complete(site.start())
        except Exception as e:  # noqa: BLE001
            logger.warning("orb bridge couldn't bind :%d (%s)", PORT, e)
            return
        logger.info("orb HTTP bridge listening on 0.0.0.0:%d", PORT)
        loop.run_forever()

    threading.Thread(target=run, daemon=True).start()
