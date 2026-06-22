#!/usr/bin/env bash
# One-shot dependency install for the Zara Desktop Orb.
# Run with: sudo ./install-deps.sh   (apt needs root; pip step drops to you)
set -e

echo "== apt packages (rendering, brain HTTP, pip) =="
apt-get update -qq
apt-get install -y \
  python3-gi-cairo \
  python3-aiohttp \
  python3-pip
# Optional fast screenshot tool fallback (portal ScreenCast is used by default):
# apt-get install -y gnome-screenshot

echo "== pip packages (voice in/out) =="
# edge-tts: TTS voice out. vosk: wake-word / speech-to-text.
SUDO_USER_HOME="$(eval echo ~"${SUDO_USER:-$USER}")"
runuser -u "${SUDO_USER:-$USER}" -- python3 -m pip install --user --break-system-packages \
  edge-tts vosk || \
  python3 -m pip install --break-system-packages edge-tts vosk

echo
echo "Done. The ScreenCast capture also needs the user service running:"
echo "  systemctl --user enable --now gnome-remote-desktop.service"
echo
echo "== window management (optional) =="
echo "On GNOME Wayland, controlling other apps' windows needs a Shell extension."
echo "Install 'Window Calls' and enable it (then log out/in):"
echo "  https://extensions.gnome.org/extension/4724/window-calls/"
echo "Without it, every other capability still works; window tools just no-op"
echo "with an install hint."
echo
echo "Then launch:  ./run.sh"
