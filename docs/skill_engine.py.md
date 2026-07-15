# `skill_engine.py`

*245 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
skill_engine.py — the orb's self-evolving skill engine.

Gives the desktop Zara the SAME runtime tool-building that main_v2/Discord have:
she can write, run-test, self-heal and save brand-new Python tools on the fly,
then call them — without leaning on the coder sub-agent.

Reuses the real engine in ``tools.tool_engine`` (where the AST firewall, the
SSRF-guarded fetch and the per-tool exec timeout live) with NO telethon client,
plus the security GATE we use on Discord: every freshly-built skill gets an LLM
risk-review and is QUARANTINED (un-runnable) until approved if flagged. Fails
closed.

    register(gw, notify=None)   # notify(text): optional UI alert for quarantines
```

## What it uses

Other code this file pulls in:

`__future__`, `asyncio`, `core.config`, `logging`

## Settings it defines

`_OLLAMA_BASE`

## Jobs (functions) it defines

- `_ollama_once(prompt: str, model: str | None=None)` — One short, synchronous completion (used by the risk reviewer).
- `register(gw, notify=None)` — Register the self-evolving skill tools into the gateway.
