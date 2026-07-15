# `brain.py`

*145 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
brain.py — route a request through Zara's actual brain (persona + memory).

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
```

## What it uses

Other code this file pulls in:

`__future__`, `logging`, `os`, `re`, `threading`, `typing`

## Settings it defines

`CHAT_URL`, `_HTTP_TIMEOUT`, `_TONE_RE`, `_LOCAL`

## Things (classes) it defines

### `_LocalGateway`

What it can do:

- `__init__(self)`
- `_ensure_loop(self)`
- `async _build(self)`
- `ask(self, message: str)`

## Jobs (functions) it defines

- `_compose(user_text: str, screen_desc: Optional[str], clipboard: Optional[str], event: str)`
- `_http_ask(message: str)`
- `ask(user_text: str='', screen_desc: Optional[str]=None, clipboard: Optional[str]=None, event: str='tapped')`
