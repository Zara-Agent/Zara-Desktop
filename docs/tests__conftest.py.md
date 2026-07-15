# `tests/conftest.py`

*31 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
Shared test fixtures for the zara-desktop suite.

core/config.py resolves DATA_DIR/MEMORY_DIR from AGENT_DATA_DIR / AGENT_MEMORY_DIR
at *import* time and calls os.makedirs() on them. The e2e agent tests import the
real agents (which import core.config), so without these env vars pointing at a
writable path the import crashes. Point them at a throwaway tmp dir before any
test module is imported, keeping the suite hermetic and out of the real
~/.zara-orb data.
```

## What it uses

Other code this file pulls in:

`os`, `sys`, `tempfile`

## Settings it defines

`_ZARA_DESKTOP`, `_PARENT`, `_TMP`

_This file defines no classes or functions — it is a script or just settings._
