#!/usr/bin/env bash
# Launch Zara.
#   default        → the web UI window  (orb · Memory · Code tabs, Strands,
#                     voice, effects) served on http://localhost:8079
#   ZARA_UI=gtk    → the legacy floating GTK orb pet (main.py)
# Notes:
# - GDK_BACKEND=x11 routes the window through XWayland on GNOME/Mutter.
# - PYTHONPATH includes the repo root so `core`, `tools`, `gateway`, etc. import.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"

export GDK_BACKEND="${GDK_BACKEND:-x11}"
export PYTHONPATH="$HERE:$REPO:${PYTHONPATH:-}"

# ── graphical-session env autodetect ──────────────────────────────────────────
# When launched from a terminal these are already set. When launched from a
# detached shell / systemd / cron they may be missing, and a GTK app with no
# DISPLAY/DBUS exits immediately. Fill in sane defaults from the live session so
# the orb starts reliably regardless of how it was invoked.
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"

if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ] && [ -S "$XDG_RUNTIME_DIR/bus" ]; then
    export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
fi

# DISPLAY: prefer an existing value; else pick the first live X/XWayland socket
# (covers :0, :1, …). ydotool/GTK both want this set.
if [ -z "${DISPLAY:-}" ]; then
    for _x in /tmp/.X11-unix/X*; do
        [ -e "$_x" ] || continue
        export DISPLAY=":${_x##*/X}"
        break
    done
    export DISPLAY="${DISPLAY:-:0}"
fi

# Wayland socket (so a native-Wayland fallback also works if XWayland is absent).
if [ -z "${WAYLAND_DISPLAY:-}" ]; then
    for _w in "$XDG_RUNTIME_DIR"/wayland-*; do
        case "$_w" in *.lock) continue;; esac
        [ -S "$_w" ] && { export WAYLAND_DISPLAY="${_w##*/}"; break; }
    done
fi

# Local brain for the laptop. prism-coder:2b (also the repo default) is the
# deliberate pick: routing-tuned 2B, native tool-calling, 100% GPU on the
# RTX 4050 even at 32K ctx. qwen2.5:7b was tried and routes tools badly
# (fires the wrong skill repeatedly) + spills to CPU at 8K ctx.
export OLLAMA_MODEL="${OLLAMA_MODEL:-dcostenco/prism-coder:2b}"

# The repo defaults its data/memory/voice dirs to Termux (/data/data/...,
# /sdcard) paths. On the desktop, point them under ~/.zara-orb so importing
# core.config doesn't try to mkdir Android paths.
ZARA_HOME="${ZARA_ORB_HOME:-$HOME/.zara-orb}"
export AGENT_DATA_DIR="${AGENT_DATA_DIR:-$ZARA_HOME/agent_data}"
export AGENT_MEMORY_DIR="${AGENT_MEMORY_DIR:-$ZARA_HOME/zara_memory}"
export AGENT_SKILLS_DIR="${AGENT_SKILLS_DIR:-$ZARA_HOME/agent_skills}"
export VOICE_DIR="${VOICE_DIR:-$ZARA_HOME/voice}"
export VOSK_MODEL_PATH="${VOSK_MODEL_PATH:-$ZARA_HOME/vosk-model}"
mkdir -p "$ZARA_HOME"

# memory_layer reads MEMORY_LAYER_DIR (NOT AGENT_MEMORY_DIR, which is the old
# sqlite stores). Pin it: it otherwise defaults to $cwd/.memory, so where the
# orb remembers things would depend on where you launched it from.
export MEMORY_LAYER_DIR="${MEMORY_LAYER_DIR:-$HERE/.memory}"

cd "$HERE"

# Share a brain with the Pi: pull her real system prompt (the laptop checkout
# drifts) and merge the .memory day files both ways, so a conversation at the
# desk is remembered on Telegram and vice versa. Backgrounded — a sleeping Pi
# must never hold up the orb — and repeated, so it keeps up while she runs.
if [ "${ZARA_PI_SYNC:-1}" = "1" ]; then
    (
        while true; do
            python3 "$HERE/pi_sync.py" --quiet >>"$ZARA_HOME/pi_sync.log" 2>&1 || true
            sleep "${ZARA_PI_SYNC_INTERVAL:-300}"
        done
    ) &
    _sync_pid=$!
    # On the way out, stop the loop and push once more, so the last thing said
    # at the desk reaches the Pi instead of waiting for a tick that never comes.
    trap 'kill "$_sync_pid" 2>/dev/null || true
          python3 "$HERE/pi_sync.py" --quiet >>"$ZARA_HOME/pi_sync.log" 2>&1 || true' EXIT
fi

if [ "${ZARA_UI:-web}" = "gtk" ]; then
    python3 main.py "$@"             # legacy floating GTK orb pet
else
    python3 web/launch.py "$@"       # web UI (orb + Memory/Code tabs + effects)
fi
