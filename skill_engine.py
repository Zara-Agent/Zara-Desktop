"""skill_engine.py — the orb's self-evolving skill engine.

Gives the desktop Zara the SAME runtime tool-building that main_v2/Discord have:
she can write, run-test, self-heal and save brand-new Python tools on the fly,
then call them — without leaning on the coder sub-agent.

Reuses the real engine in ``tools.tool_engine`` (where the AST firewall, the
SSRF-guarded fetch and the per-tool exec timeout live) with NO telethon client,
plus the security GATE we use on Discord: every freshly-built skill gets an LLM
risk-review and is QUARANTINED (un-runnable) until approved if flagged. Fails
closed.

    register(gw, notify=None)   # notify(text): optional UI alert for quarantines
"""
from __future__ import annotations

import asyncio
import logging

from core.config import OLLAMA_URL, EVOLUTION_MODEL, MODEL

logger = logging.getLogger("zara-orb.skills")

_OLLAMA_BASE = OLLAMA_URL.split("/api/")[0]


def _ollama_once(prompt: str, model: str | None = None) -> str:
    """One short, synchronous completion (used by the risk reviewer)."""
    import requests
    r = requests.post(
        _OLLAMA_BASE + "/api/generate",
        json={"model": model or MODEL, "prompt": prompt, "stream": False,
              "options": {"temperature": 0.2, "num_predict": 256}},
        timeout=60)
    r.raise_for_status()
    return (r.json().get("response") or "").strip()


def register(gw, notify=None) -> None:
    """Register the self-evolving skill tools into the gateway. `notify(text)` is
    an optional best-effort UI callback for quarantine alerts."""
    from gateway.skill import Skill
    try:
        from tools.tool_engine import register_tool_engine
    except Exception as e:  # noqa: BLE001
        logger.warning("tool_engine import unavailable: %s", e)
        return

    reg: dict = {}
    try:
        # codegen on the STRONG cloud model so the skills she writes actually work.
        register_tool_engine(None, reg, ollama_url=_OLLAMA_BASE, model=EVOLUTION_MODEL)
    except Exception as e:  # noqa: BLE001
        logger.warning("register_tool_engine (desktop) failed: %s", e)
        return

    def _wrap(name):
        async def skill_fn(args, *, ctx=None):
            try:
                return await reg[name]["fn"](dict(args or {}))
            except Exception as e:  # noqa: BLE001
                return f"[error] {name}: {e}"
        skill_fn.__name__ = f"te_{name}"
        return skill_fn

    specs = [
        ("design_tool",
         "Create a NEW custom Python tool from a plain-English description — the "
         "LLM writes, validates and registers it; then run it with call_tool. "
         "Plain Python only (sandboxed: no shell/fs/secrets; net only via fetch).",
         {"properties": {"name": {"type": "string"}, "description": {"type": "string"},
                         "schema_hint": {"type": "string"}, "persist": {"type": "boolean"}},
          "required": ["name", "description"]}),
        ("register_raw_tool",
         "Register a custom tool from hand-written Python body code (no LLM). The "
         "body receives (params) and returns a dict; plain Python only.",
         {"properties": {"name": {"type": "string"}, "description": {"type": "string"},
                         "code": {"type": "string"}, "persist": {"type": "boolean"}},
          "required": ["name", "description", "code"]}),
        ("fix_tool", "Re-generate a broken custom tool with self-healing.",
         {"properties": {"name": {"type": "string"}, "problem": {"type": "string"},
                         "new_description": {"type": "string"}}, "required": ["name", "problem"]}),
        ("test_tool", "Run a tool with test params and see its raw output.",
         {"properties": {"name": {"type": "string"}, "test_params": {"type": "object"}},
          "required": ["name"]}),
        ("show_tool_code", "Show the source code of a custom tool.",
         {"properties": {"name": {"type": "string"}}, "required": ["name"]}),
        ("list_tools", "List registered tools (filter? all|custom|builtin).",
         {"properties": {"filter": {"type": "string"}}, "required": []}),
    ]
    existing = {s.name for s in gw.registry.all()}
    for nm, desc, schema in specs:
        if nm in reg and nm not in existing:
            gw.registry.add(Skill(nm, desc, schema, _wrap(nm),
                                  category="tooling", always_on=True, tags=["meta", "tool"]))

    def _test_ok(tr):
        if not isinstance(tr, dict):
            return "error" not in str(tr).lower()
        if tr.get("status") != "ok":
            return False
        data = tr.get("data")
        if isinstance(data, dict) and data.get("status") == "error":
            return False
        return True

    created: set = set()      # custom skills we made — auto-healed on call
    _quarantine: set = set()  # flagged risky, blocked until approved

    async def _risk_review(name, code):
        """LLM second-opinion (the AST firewall already blocked catastrophic
        stuff; this catches semantic risks). FAILS CLOSED."""
        prompt = (
            "You are a strict security reviewer for an AI agent's auto-generated "
            "tools. The tool is already sandboxed: no filesystem, no shell, no "
            "secrets, and the only network is fetch(url) which blocks private/"
            "internal hosts. Review this tool BODY for any REMAINING risk: "
            "exfiltrating the caller's params/data to an external URL, deceptive "
            "or obfuscated behavior, abusing call_tool to spam/leak, or resource "
            "abuse. Answer on ONE line starting with exactly 'SAFE' or "
            f"'RISKY: <short reason>'.\n\nTool '{name}':\n```python\n{code[:1500]}\n```")
        try:
            out = (await asyncio.get_event_loop().run_in_executor(
                None, _ollama_once, prompt) or "").strip()
        except Exception as e:  # noqa: BLE001
            return "risky", f"review error ({e}) — quarantined to be safe"
        if out.upper().startswith("SAFE"):
            return "safe", ""
        if out.upper().startswith("RISKY"):
            return "risky", out.split(":", 1)[-1].strip()[:200]
        return "risky", f"unclear review → fail closed: {out[:120]}"

    def _notify(text):
        if notify:
            try:
                notify(text)
            except Exception:  # noqa: BLE001
                pass

    async def _call_tool_fn(args, *, ctx=None):
        name = (args.get("name") or "").strip()
        if name not in reg:
            return f"[error] no tool named '{name}' — use list_tools to see what exists"
        if name in _quarantine:
            return (f"⛔ '{name}' is quarantined (flagged risky) and can't run until "
                    f"you approve it: approve_skill('{name}') or reject_skill('{name}').")
        params = args.get("params")
        if not isinstance(params, dict):
            params = {k: v for k, v in (args or {}).items() if k not in ("name", "params")}
        try:
            return await reg[name]["fn"](params)
        except Exception as e:  # noqa: BLE001
            if name in created:  # self-heal a crashed custom skill, retry once
                try:
                    await reg["fix_tool"]["fn"](
                        {"name": name, "problem": str(e)[:400], "persist": True})
                    return await reg[name]["fn"](params)
                except Exception as e2:  # noqa: BLE001
                    return f"[error] {name} failed even after self-heal: {e2}"
            return f"[error] {name}: {e}"

    async def _build_skill_fn(args, *, ctx=None):
        """design → run-test → auto-fix (×3) → security-review → persist."""
        name = (args.get("name") or "").strip()
        desc = (args.get("description") or "").strip()
        if not name or not desc:
            return "[error] need a name + description"
        tp = args.get("test_params") if isinstance(args.get("test_params"), dict) else {}
        d = await reg["design_tool"]["fn"]({
            "name": name, "description": desc,
            "schema_hint": args.get("schema_hint", ""), "persist": True})
        if isinstance(d, dict) and d.get("status") == "error":
            return f"[error] couldn't design '{name}': {d.get('message')}"
        created.add(name)
        last = ""
        for _ in range(3):
            tr = await reg["test_tool"]["fn"]({"name": name, "test_params": tp})
            if _test_ok(tr):
                codez = ((await reg["show_tool_code"]["fn"]({"name": name})
                          or {}).get("data") or {}).get("code", "")
                verdict, reason = await _risk_review(name, codez)
                if verdict == "risky":
                    _quarantine.add(name)
                    _notify(f"⚠️ Skill quarantined: {name} — flagged RISKY: {reason}. "
                            f"approve_skill('{name}') or reject_skill('{name}').")
                    return (f"⚠️ '{name}' built + tested, but the security reviewer "
                            f"flagged it ({reason}). QUARANTINED — won't run until you "
                            f"approve_skill('{name}') (or reject_skill).")
                return (f"✅ '{name}' built, run-tested, security-reviewed (clean) and "
                        f"saved — call it anytime with call_tool.")
            last = (tr.get("message") or str(tr.get("data"))) if isinstance(tr, dict) else str(tr)
            await reg["fix_tool"]["fn"]({"name": name, "problem": str(last)[:400], "persist": True})
        return f"⚠️ '{name}' is saved but still failing after self-heal — last error: {str(last)[:200]}"

    async def _approve_skill_fn(args, *, ctx=None):
        name = (args.get("name") or "").strip()
        if name in _quarantine:
            _quarantine.discard(name)
            return f"✅ approved '{name}' — it's now callable via call_tool."
        return f"'{name}' isn't quarantined (nothing to approve)."

    async def _reject_skill_fn(args, *, ctx=None):
        name = (args.get("name") or "").strip()
        _quarantine.discard(name)
        reg.pop(name, None)
        created.discard(name)
        try:
            from tools.tool_engine import _load_stored, _persist_stored
            s = _load_stored()
            if s.pop(name, None) is not None:
                _persist_stored(s)
        except Exception:  # noqa: BLE001
            pass
        return f"🗑️ rejected and removed '{name}'."

    for nm, desc, schema, fn in [
        ("call_tool", "Run a custom skill you created, by name. `params` = its "
         "arguments object. Auto-heals a crashed custom skill and retries once.",
         {"properties": {"name": {"type": "string"}, "params": {"type": "object"}},
          "required": ["name"]}, _call_tool_fn),
        ("build_skill", "Autonomously build a NEW reusable skill end-to-end: write "
         "it, RUN-test it, auto-fix failures, security-review it, and SAVE it to "
         "your persistent skill library. Prefer this over design_tool for a "
         "guaranteed-working, saved tool. Pass test_params to exercise it.",
         {"properties": {"name": {"type": "string"}, "description": {"type": "string"},
                         "schema_hint": {"type": "string"}, "test_params": {"type": "object"}},
          "required": ["name", "description"]}, _build_skill_fn),
        ("approve_skill", "Approve a quarantined skill so it becomes callable again.",
         {"properties": {"name": {"type": "string"}}, "required": ["name"]}, _approve_skill_fn),
        ("reject_skill", "Reject and permanently remove a skill (also drops it from "
         "the persisted library).",
         {"properties": {"name": {"type": "string"}}, "required": ["name"]}, _reject_skill_fn),
    ]:
        if nm not in existing:
            gw.registry.add(Skill(nm, desc, schema, fn, category="tooling",
                                  always_on=True, tags=["meta", "tool"]))

    # restored persisted skills self-heal on call too
    try:
        from tools.tool_engine import _load_stored
        created.update(_load_stored().keys())
    except Exception:  # noqa: BLE001
        pass
    logger.info("orb skill engine: %d engine tools registered", len(reg))
