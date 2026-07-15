# `web/launch.py`

*124 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
launch.py — open the Zara web interface in a real window on this desktop.

Runs web_server (the orb UI on :8079) as a SEPARATE process and shows it in a
WebKitGTK window. Software-GL env is set so it renders on XWayland without a
GPU GL context.

IMPORTANT — why the server runs in its own process: web_server.start() warms up
the full agent/LLM stack (ollama client, memory embeddings — which pull in
torch/CUDA). Initialising that in the SAME process as a WebKitGTK window SEGVs
the renderer (torch/CUDA and WebKit's GL/Cairo fight over the driver, crashing
with gtk_text_attributes_ref / pango_layout_new asserts). Keeping the window
process free of any agent imports — it only talks HTTP to localhost — fixes it.

    cd zara-desktop && python3 web/launch.py
```

## What it uses

Other code this file pulls in:

`__future__`, `atexit`, `gi`, `gi.repository`, `os`, `subprocess`, `sys`, `time`, `urllib.request`

## Settings it defines

`_HERE`, `_DESK`, `_REPO`, `_ZH`, `_MESA_EGL`, `PORT`

## Jobs (functions) it defines

- `_stop_server()`
