"""Shared test fixtures for the zara-desktop suite.

core/config.py resolves DATA_DIR/MEMORY_DIR from AGENT_DATA_DIR / AGENT_MEMORY_DIR
at *import* time and calls os.makedirs() on them. The e2e agent tests import the
real agents (which import core.config), so without these env vars pointing at a
writable path the import crashes. Point them at a throwaway tmp dir before any
test module is imported, keeping the suite hermetic and out of the real
~/.zara-orb data.
"""
import os
import sys
import tempfile

# The e2e agent tests import `agents.*` and `core.config`, which live in the
# PARENT repo (~/Desktop/Zara), while `web_server` lives here in zara-desktop.
# At runtime run.sh puts the parent on PYTHONPATH; a bare `pytest` from this
# dir does not, so `import agents.coding_agent` fails with ModuleNotFoundError
# unless we add both dirs ourselves. Do it here so the suite is hermetic and
# passes regardless of cwd / PYTHONPATH.
_ZARA_DESKTOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PARENT = os.path.dirname(_ZARA_DESKTOP)
for _p in (_ZARA_DESKTOP, _PARENT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_TMP = os.path.join(tempfile.gettempdir(), "zara-desktop-test-data")
os.environ.setdefault("AGENT_DATA_DIR", os.path.join(_TMP, "agent_data"))
os.environ.setdefault("AGENT_MEMORY_DIR", os.path.join(_TMP, "zara_memory"))
os.makedirs(os.environ["AGENT_DATA_DIR"], exist_ok=True)
os.makedirs(os.environ["AGENT_MEMORY_DIR"], exist_ok=True)
