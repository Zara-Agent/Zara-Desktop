# `agent.py`

*518 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
agent.py — the orb's LOCAL agentic actor: lets Zara actually DO things on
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
```

## What it uses

Other code this file pulls in:

`__future__`, `logging`, `os`, `re`, `threading`, `typing`

## Settings it defines

`_TONE_RE`, `_DESKTOP_NOTE`, `_TEAM`, `_ACTOR`

## Things (classes) it defines

### `_Actor`

Persistent background asyncio loop hosting one AgentLoop with the desktop tools.

What it can do:

- `__init__(self)`
- `_ensure_loop(self)`
- `async _build(self)` — Build a FULL Gateway (same path Discord uses) so the orb gets memory recall + write-gate + persona + the gateway's own tools — then register the desktop action tools on top.
- `async _drain(q, cb)` — Forward each live tool-progress string from the agent loop's status queue to the UI callback (e.g.
- `async _turn(self, chat_id, message, on_progress)`
- `act(self, message: str, on_progress=None)`

## Jobs (functions) it defines

- `_build_skills()`
- `_load_team()` — Import the sub-agent modules so they self-register into the run_agent team registry.
- `_team_count()`
- `set_delivery_callback(fn)` — Register a UI callback fn(text) that delivers a finished sub-agent result (Rhea/Sia/…) to the orb
- `async _delegation_sink(canonical, pet, result, saved_rel)` — Gateway calls this when a backgrounded sub-agent finishes;
- `warm()` — Pre-build the gateway (so skills load) without running a chat turn.
- `act(user_text: str, screen_desc: Optional[str]=None, clipboard: Optional[str]=None, on_progress=None)` — Run an agentic turn that can take real actions on the laptop.
