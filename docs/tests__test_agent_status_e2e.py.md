# `tests/test_agent_status_e2e.py`

*81 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
End-to-end: every specialist agent's run_task must produce a
thinking -> idle agent_status pair on web_server's SSE stream. Agents are
called with no gateway in context, which each already handles by returning
a clean error (see tests/test_coding_agent.py, test_hiring_agent.py,
test_ml_intern_agent.py at the top-level repo) — no network calls, no LLM
calls, fast and deterministic. researcher_agent doesn't have that gateway
guard (it always calls deep_research), so deep_research is monkeypatched
here instead to avoid a real network/LLM call.
```

## What it uses

Other code this file pulls in:

`asyncio`, `pytest`

## Jobs (functions) it defines

- `_import_all_agents()`
- `async _drive_one(name: str)`
- `test_coder_emits_thinking_then_idle()`
- `test_reasoner_emits_thinking_then_idle()`
- `test_ml_intern_emits_thinking_then_idle()`
- `test_recruiter_emits_thinking_then_idle()`
- `test_researcher_emits_thinking_then_idle(monkeypatch)`
