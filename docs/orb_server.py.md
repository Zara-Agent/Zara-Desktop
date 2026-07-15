# `orb_server.py`

*140 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
orb_server.py — LAN HTTP bridge between the phone's discord_bot and the orb.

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
```

## What it uses

Other code this file pulls in:

`__future__`, `asyncio`, `logging`, `os`, `threading`

## Settings it defines

`PORT`

## Jobs (functions) it defines

- `_set_webhook(url)`
- `async _act(request)`
- `async _config(request)`
- `async _health(request)`
- `_json(request, obj, status=200)`
- `mirror(user_text: str, reply: str)` — Best-effort: post a local orb exchange into #pc via the cached webhook.
- `post_image(data: bytes, caption: str='')` — Upload a PNG into #pc via the cached webhook (multipart).
- `webhook_ready()`
- `start()` — Launch the HTTP bridge in a daemon thread (own asyncio loop).
