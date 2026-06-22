#!/usr/bin/env bash
# Launch the Zara web UI. Self-contained for a GNOME custom keyboard shortcut /
# .desktop launcher (which run the command directly — no shell, no cd, no ~).
# Delegates to run.sh so it gets the robust DISPLAY/DBUS/Wayland/env autodetect.
# Logs to /tmp/zara-web.log for debugging.
exec /home/saxil/Desktop/Zara/zara-desktop/run.sh >> /tmp/zara-web.log 2>&1
