"""launch.py — open the Zara web interface in a real window on this desktop.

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
"""
from __future__ import annotations
import os, sys, time

# resolve repo imports (core, agent, security, gateway, …) + zara-desktop
_HERE = os.path.dirname(os.path.abspath(__file__))
_DESK = os.path.dirname(_HERE)
_REPO = os.path.dirname(_DESK)
sys.path[:0] = [_DESK, _REPO]

# data dirs (mirror run.sh) so importing core.config doesn't hit Termux paths
_ZH = os.path.expanduser(os.environ.get("ZARA_ORB_HOME", "~/.zara-orb"))
os.environ.setdefault("AGENT_DATA_DIR", f"{_ZH}/agent_data")
os.environ.setdefault("AGENT_MEMORY_DIR", f"{_ZH}/zara_memory")
os.environ.setdefault("AGENT_SKILLS_DIR", f"{_ZH}/agent_skills")
os.environ.setdefault("VOICE_DIR", f"{_ZH}/voice")
os.environ.setdefault("VOSK_MODEL_PATH", f"{_ZH}/vosk-model")
os.makedirs(_ZH, exist_ok=True)

# render on XWayland without a GL context
os.environ.setdefault("GDK_BACKEND", "x11")
os.environ.setdefault("DISPLAY", ":0")
os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
# Force the mesa/llvmpipe (CPU) GL stack and forbid the nvidia EGL vendor.
# WebKit always probes EGL at startup; on this box glvnd was selecting
# libEGL_nvidia, whose XWayland path SEGVs the process. Pinning the EGL vendor
# to mesa + llvmpipe keeps that probe on the software path that doesn't crash.
_MESA_EGL = "/usr/share/glvnd/egl_vendor.d/50_mesa.json"
if os.path.exists(_MESA_EGL):
    os.environ.setdefault("__EGL_VENDOR_LIBRARY_FILENAMES", _MESA_EGL)
os.environ.setdefault("__GLX_VENDOR_LIBRARY_NAME", "mesa")
os.environ.setdefault("GALLIUM_DRIVER", "llvmpipe")
os.environ.setdefault("MESA_LOADER_DRIVER_OVERRIDE", "llvmpipe")

PORT = int(os.environ.setdefault("ORB_WEB_PORT", "8079"))

# Free a stale server still holding the port (from a previous launch).
import subprocess, atexit, urllib.request
subprocess.run(["fuser", "-k", f"{PORT}/tcp"], capture_output=True)
time.sleep(0.6)

# Start web_server in its OWN process (see module docstring). It inherits this
# env (data dirs, ORB_WEB_PORT, GL pins) and runs the agent warmup in isolation.
_srv = subprocess.Popen([sys.executable, "web_server.py"], cwd=_DESK, env=os.environ.copy())
@atexit.register
def _stop_server():
    try: _srv.terminate(); _srv.wait(timeout=5)
    except Exception:
        try: _srv.kill()
        except Exception: pass

# Wait for the server to bind (poll instead of a fixed sleep).
for _ in range(60):
    if _srv.poll() is not None:        # server died on startup
        sys.exit("web_server exited before binding — see its log above")
    try:
        urllib.request.urlopen(f"http://localhost:{PORT}/", timeout=1).read(1)
        break
    except Exception:
        time.sleep(0.5)

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2  # noqa: E402

_logo = os.path.join(_HERE, "zara-logo.png")
try:                                  # so the dock/taskbar shows Zara, not a gear
    Gtk.Window.set_default_icon_from_file(_logo)
except Exception:
    pass

win = Gtk.Window()
win.set_title("Zara")
win.set_default_size(1480, 920)
try:
    win.set_icon_from_file(_logo)
    win.set_wmclass("Zara", "Zara")   # match StartupWMClass in Zara.desktop (X11)
except Exception:
    pass
win.connect("destroy", Gtk.main_quit)
# Plain WebView. (We previously used an ephemeral WebContext to dodge asset
# caching, but new_ephemeral()/new_with_context() forces a fresh EGL/GL context
# that SIGABRTs under software-GL XWayland. Cache-busting is handled instead by
# the server's no-cache headers + the ?t= URL below, which is sufficient.)
view = WebKit2.WebView()
try:
    s = view.get_settings()
    s.set_property("enable-page-cache", False)
    # Never let WebKit touch the GPU. The whole UI (orb + graphs) is canvas-2D —
    # nothing needs WebGL anymore — and on this nvidia/XWayland stack WebKit's
    # accelerated path SEGVs (gtk_text_attributes_ref / EGL aborts). NEVER forces
    # all rendering through the CPU, which is the only configuration that stays up.
    try:
        s.set_property("hardware-acceleration-policy",
                       WebKit2.HardwareAccelerationPolicy.NEVER)
    except Exception:
        pass
    try: s.set_property("enable-webgl", False)
    except Exception: pass
except Exception:
    pass
win.add(view)
view.load_uri(f"http://localhost:{PORT}/?t={int(time.time())}")   # cache-buster
win.show_all()
print(f"Zara web interface → http://localhost:{PORT}  (window open; close it or Ctrl-C to quit)")
Gtk.main()
