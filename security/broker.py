"""broker.py — the permission broker: "full access, with guardrails".

Every action the orb wants to take on the computer passes through `decide()`,
which sorts it into three tiers (Balanced autonomy):

  TIER 0 (auto)    : read-only / safe / reversible  -> run, no prompt.
  TIER 1 (confirm) : writes, app launch, broad cmds -> ask the user
                     (Allow / Deny / Always-allow); "Always" persists a rule.
  TIER 2 (block)   : destructive / privileged       -> refuse unless an
                     explicit env unlock is set, and even then confirm.

Classification is intentionally permissive ("just do it" autonomy): shell
commands are tiered by pattern match — privilege/catastrophic → BLOCK,
destructive/install/remote-exec (rm, dd, apt install, curl|sh) → CONFIRM,
everything else → ALLOW. This is NOT an allowlist sandbox: the orb (unlike the
coder agent, which IS locked down via core.safe_exec) is trusted to run general
commands on the machine. The real backstops are: privilege escalation still
needs the OS sudo/keyring, the pattern blocks catastrophic damage, and
panic/pause freezes everything instantly.

Cross-cutting rails: a size-capped audit log, a persisted always-allow policy
(keyed on the exact command, so grants aren't over-broad), and a panic/pause
switch that freezes ALL actions.

The UI registers a confirm callback via `set_confirm_handler`. Without one,
Tier-1 actions are denied (fail safe).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)

_HOME = Path(os.path.expanduser(os.environ.get("ZARA_ORB_HOME", "~/.zara-orb")))
_HOME.mkdir(parents=True, exist_ok=True)
_AUDIT = _HOME / "audit.log"
_POLICY = _HOME / "policy.json"

# Tier-2 unlocks (off by default). Even unlocked, Tier-2 still needs a confirm.
_UNLOCK_DESTRUCTIVE = os.environ.get("ZARA_ALLOW_DESTRUCTIVE", "0") == "1"

ALLOW, CONFIRM, BLOCK = "allow", "confirm", "block"

# privilege / installer markers we never auto-run
_PRIVILEGE_RE = re.compile(r"\b(sudo|su|pkexec|doas)\b")
_INSTALL_RE = re.compile(r"\b(apt|apt-get|dpkg|snap|pip|pip3|npm)\b\s+\b(install|i|add|remove|purge)\b")

# CATASTROPHIC — system-destroying / irreversible: BLOCKED outright (tier 2).
_CATASTROPHIC_RES = [
    re.compile(r"\b(dd|mkfs\.?\w*|wipefs|fdisk|parted|sgdisk)\b"),  # disk wipe
    re.compile(r">\s*/dev/[a-z]"),                    # overwrite a device node
    re.compile(r":\s*\(\s*\)\s*\{"),                  # fork bomb
    re.compile(r"\bchmod\b.*-R.*\s/(\s|$)|\bchown\b.*-R.*\s/(\s|$)"),  # perms on /
    re.compile(r"\brm\b[^|;&]*-\w*[rf][^|;&]*\s(/|~|\*)(\s|$)"),  # rm -rf / ~ *
]
# DESTRUCTIVE — deletes / history-rewrite: CONFIRM (tier 1), not blocked.
_DESTRUCTIVE_RES = [
    re.compile(r"\brm(dir)?\b"),                  # any rm / rmdir → confirm
    re.compile(r"\b(shred|truncate)\b"),
    re.compile(r"\bgit\b.*\breset\b.*--hard|\bgit\b.*\bclean\b.*-\w*f"),
]
# REMOTE-EXEC — "download something and run it" (curl|sh, wget|bash, fetch|python):
# the classic RCE one-liner. CONFIRM (tier 1) so it can't slip through as tier 0.
_NETEXEC_RE = re.compile(
    r"\b(curl|wget|fetch)\b[^|]*\|\s*(sudo\s+)?(ba|z|d)?sh\b"
    r"|\b(curl|wget|fetch)\b[^|]*\|\s*(python3?|perl|ruby|node)\b")


def _is_catastrophic(cmd: str) -> bool:
    return any(r.search(cmd) for r in _CATASTROPHIC_RES)


def _is_destructive(cmd: str) -> bool:
    return any(r.search(cmd) for r in _DESTRUCTIVE_RES)


@dataclass
class Decision:
    verdict: str          # ALLOW | CONFIRM | BLOCK
    tier: int
    reason: str
    summary: str          # human-readable one-liner for the confirm bubble / log


class Broker:
    def __init__(self) -> None:
        self._paused = False
        self._confirm: Optional[Callable[[str, str], bool]] = None
        self._always: dict = self._load_policy()

    # ── panic / pause ────────────────────────────────────────────────────
    def pause(self) -> None:
        self._paused = True
        self._audit("PAUSE", "all actions frozen", BLOCK)

    def resume(self) -> None:
        self._paused = False
        self._audit("RESUME", "actions re-enabled", ALLOW)

    @property
    def paused(self) -> bool:
        return self._paused

    # ── confirm handler (set by UI) ──────────────────────────────────────
    def set_confirm_handler(self, fn: Callable[[str, str], bool]) -> None:
        """fn(summary, detail) -> True to allow once. The UI may itself offer
        an 'Always allow' that calls `remember()`."""
        self._confirm = fn

    # ── classification ───────────────────────────────────────────────────
    # "Just do it" autonomy: anything non-destructive runs instantly (tier 0).
    # Only deletes / installs / writes-outside-home confirm (tier 1); only
    # privilege-escalation and catastrophic system damage are blocked (tier 2).
    def classify_shell(self, command: str) -> Decision:
        cmd = command.strip()
        if _PRIVILEGE_RE.search(cmd) or _is_catastrophic(cmd):
            return Decision(BLOCK, 2, "privileged / catastrophic command", f"run: {cmd}")
        if _is_destructive(cmd) or _INSTALL_RE.search(cmd) or _NETEXEC_RE.search(cmd):
            return Decision(CONFIRM, 1, "destructive / install / remote-exec command", f"run: {cmd}")
        return Decision(ALLOW, 0, "command", f"run: {cmd}")

    def classify_path_write(self, path: str, op: str) -> Decision:
        from pathlib import Path as _P
        try:
            rp = _P(os.path.expanduser(path)).resolve()
        except Exception:  # noqa: BLE001
            rp = _P(os.path.expanduser(path))
        s = str(rp)
        # Never touch system locations.
        for bad in ("/etc", "/usr", "/bin", "/sbin", "/boot", "/sys",
                    "/proc", "/dev", "/lib", "/lib64", "/root"):
            if s == bad or s.startswith(bad + "/"):
                return Decision(BLOCK, 2, "system path", f"{op}: {s}")
        home = _P(os.path.expanduser("~")).resolve()
        inside_home = rp == home or home in rp.parents
        op0 = op.split()[0].lower() if op else ""
        if op0 == "trash":
            return Decision(CONFIRM, 1, "delete to trash", f"{op}: {path}")
        if not inside_home:
            return Decision(CONFIRM, 1, "write outside home", f"{op}: {path}")
        return Decision(ALLOW, 0, "file write", f"{op}: {path}")

    def classify_path_read(self, path: str) -> Decision:
        return Decision(ALLOW, 0, "read", f"read: {path}")

    def classify_launch(self, target: str) -> Decision:
        return Decision(ALLOW, 0, "launch app / open", f"open: {target}")

    def classify_window(self, op: str, target: str) -> Decision:
        # Window ops are reversible UI tweaks → just do them.
        return Decision(ALLOW, 0, f"window {op}", f"window {op}: {target}")

    def classify_input(self, op: str, target: str) -> Decision:
        # Cursor/keyboard automation — "just do it" autonomy (the user asked for
        # auto manual-tasks). Powerful, but the OS keyring/sudo still gate the
        # truly sensitive stuff, and panic/pause freezes it instantly.
        return Decision(ALLOW, 0, f"input {op}", f"input {op}: {target}")

    # ── the gate ─────────────────────────────────────────────────────────
    def authorize(self, decision: Decision) -> bool:
        """Resolve a Decision to a final allow/deny, applying panic, policy,
        Tier-2 unlock, and the confirm handler. Always audited."""
        if self._paused:
            self._audit("DENY(paused)", decision.summary, decision.tier)
            return False

        if decision.verdict == ALLOW:
            self._audit("ALLOW", decision.summary, 0)
            return True

        if decision.verdict == BLOCK:
            if decision.tier == 2 and _UNLOCK_DESTRUCTIVE:
                ok = self._ask(decision, force=True)
                self._audit("ALLOW(unlocked)" if ok else "DENY(unlocked)",
                            decision.summary, 2)
                return ok
            self._audit("BLOCK", f"{decision.summary} [{decision.reason}]", 2)
            return False

        # CONFIRM (tier 1)
        if self._is_remembered(decision.summary):
            self._audit("ALLOW(always)", decision.summary, 1)
            return True
        ok = self._ask(decision)
        self._audit("ALLOW(confirmed)" if ok else "DENY(confirmed)",
                    decision.summary, 1)
        return ok

    def _ask(self, decision: Decision, force: bool = False) -> bool:
        if self._confirm is None:
            logger.info("broker: no confirm handler; denying %s", decision.summary)
            return False
        detail = f"[tier {decision.tier}] {decision.reason}"
        if force:
            detail = "⚠ DESTRUCTIVE — " + detail
        try:
            return bool(self._confirm(decision.summary, detail))
        except Exception as e:  # noqa: BLE001
            logger.warning("broker: confirm handler error: %s", e)
            return False

    # ── always-allow policy ──────────────────────────────────────────────
    def remember(self, summary: str) -> None:
        self._always[summary] = time.time()
        self._save_policy()
        self._audit("REMEMBER", summary, 1)

    def _is_remembered(self, summary: str) -> bool:
        return summary in self._always

    def _load_policy(self) -> dict:
        try:
            return json.loads(_POLICY.read_text())
        except Exception:  # noqa: BLE001
            return {}

    def _save_policy(self) -> None:
        try:
            _POLICY.write_text(json.dumps(self._always, indent=2))
        except Exception as e:  # noqa: BLE001
            logger.debug("broker: policy save failed: %s", e)

    # ── audit log ────────────────────────────────────────────────────────
    def _audit(self, verdict: str, summary: str, tier: int) -> None:
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{verdict}\tT{tier}\t{summary}\n"
        try:
            # cap growth: when the log passes 1MB, keep only the most recent ~half
            if _AUDIT.exists() and _AUDIT.stat().st_size > 1_000_000:
                tail = _AUDIT.read_text(errors="ignore").splitlines(keepends=True)[-5000:]
                _AUDIT.write_text("".join(tail))
            with _AUDIT.open("a") as f:
                f.write(line)
        except Exception:  # noqa: BLE001
            pass
        logger.info("audit: %s", line.strip())


# shared singleton
BROKER = Broker()
