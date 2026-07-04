"""End-to-end: every specialist agent's run_task must produce a
thinking -> idle agent_status pair on web_server's SSE stream. Agents are
called with no gateway in context, which each already handles by returning
a clean error (see tests/test_coding_agent.py, test_hiring_agent.py,
test_ml_intern_agent.py at the top-level repo) — no network calls, no LLM
calls, fast and deterministic. researcher_agent doesn't have that gateway
guard (it always calls deep_research), so deep_research is monkeypatched
here instead to avoid a real network/LLM call.
"""
import asyncio

import pytest


@pytest.fixture(autouse=True)
def _import_all_agents():
    # Import so each specialist self-registers into _AGENT_REGISTRY (mirrors
    # discord_bot.py's own startup import, per its comment at line ~1053).
    import agents.coding_agent        # noqa: F401
    import agents.reasoning_agent     # noqa: F401
    import agents.ml_intern_agent     # noqa: F401
    import agents.researcher_agent    # noqa: F401
    import agents.hiring_agent        # noqa: F401


async def _drive_one(name: str):
    import web_server as ws
    import agents.subagent_base as sb
    from agents.subagent_base import _AGENT_REGISTRY, add_status_listener

    # add_status_listener has no dedup and this helper runs once per test
    # function in the same pytest session — without clearing first, listeners
    # accumulate (test 2 has 2x ws._push_agent_status registered, test 3 has
    # 3x, ...), so a single status transition fires N duplicate SSE events
    # and later tests see e.g. ["thinking","thinking","idle","idle"] instead
    # of ["thinking","idle"]. Reset before each call so every test starts
    # from a clean slate regardless of how many ran before it in this session.
    sb._STATUS_LISTENERS.clear()
    ws._LOOP = asyncio.get_running_loop()
    add_status_listener(ws._push_agent_status)
    q: asyncio.Queue = asyncio.Queue()
    ws._SSE_SUBS.add(q)
    try:
        agent = _AGENT_REGISTRY[name]
        await agent.run_task("smoke status check", context={}, chat_id=1)
        # give the loop one tick to run the call_soon_threadsafe callback
        await asyncio.sleep(0)
        statuses = []
        while not q.empty():
            event, data = q.get_nowait()
            if event == "agent_status" and data["agent"] == name:
                statuses.append(data["status"])
        return statuses
    finally:
        ws._SSE_SUBS.discard(q)


def test_coder_emits_thinking_then_idle():
    assert asyncio.run(_drive_one("coder")) == ["thinking", "idle"]


def test_reasoner_emits_thinking_then_idle():
    assert asyncio.run(_drive_one("reasoner")) == ["thinking", "idle"]


def test_ml_intern_emits_thinking_then_idle():
    assert asyncio.run(_drive_one("ml_intern")) == ["thinking", "idle"]


def test_recruiter_emits_thinking_then_idle():
    assert asyncio.run(_drive_one("recruiter")) == ["thinking", "idle"]


def test_researcher_emits_thinking_then_idle(monkeypatch):
    import agents.deep_research as dr

    async def _fake_deep_research(topic, llm_async, **kwargs):
        return ("fake report", [])
    monkeypatch.setattr(dr, "deep_research", _fake_deep_research)
    assert asyncio.run(_drive_one("researcher")) == ["thinking", "idle"]
