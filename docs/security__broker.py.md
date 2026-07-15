# `security/broker.py`

*247 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
broker.py — the permission broker: "full access, with guardrails".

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
```

## What it uses

Other code this file pulls in:

`__future__`, `dataclasses`, `json`, `logging`, `os`, `pathlib`, `re`, `time`, `typing`

## Settings it defines

`_HOME`, `_AUDIT`, `_POLICY`, `_UNLOCK_DESTRUCTIVE`, `_PRIVILEGE_RE`, `_INSTALL_RE`, `_CATASTROPHIC_RES`, `_DESTRUCTIVE_RES`, `_NETEXEC_RE`, `BROKER`

## Things (classes) it defines

### `Decision`

### `Broker`

What it can do:

- `__init__(self)`
- `pause(self)`
- `resume(self)`
- `paused(self)`
- `set_confirm_handler(self, fn: Callable[[str, str], bool])` — fn(summary, detail) -> True to allow once.
- `classify_shell(self, command: str)`
- `classify_path_write(self, path: str, op: str)`
- `classify_path_read(self, path: str)`
- `classify_launch(self, target: str)`
- `classify_window(self, op: str, target: str)`
- `classify_input(self, op: str, target: str)`
- `authorize(self, decision: Decision)` — Resolve a Decision to a final allow/deny, applying panic, policy, Tier-2 unlock, and the confirm handler.
- `_ask(self, decision: Decision, force: bool=False)`
- `remember(self, summary: str)`
- `_is_remembered(self, summary: str)`
- `_load_policy(self)`
- `_save_policy(self)`
- `_audit(self, verdict: str, summary: str, tier: int)`

## Jobs (functions) it defines

- `_is_catastrophic(cmd: str)`
- `_is_destructive(cmd: str)`
