"""vision.py — turn a screen frame into a text description.

Thin wrapper over the repo's ``tools.video_tools.describe_image`` (which calls
the local Ollama VISION_MODEL with a gemma fallback). We downscale the frame
first — a 1920x1080 PNG is needlessly large for a screen-context description
and slows the VLM down.

    desc = describe_screen(pil_image_or_path)   # -> str ("" on failure)

Requires the repo root on PYTHONPATH (run.sh handles that). Degrades to "" if
the repo / Ollama isn't importable so the orb still runs.
"""
from __future__ import annotations

import logging
import tempfile
import uuid
from pathlib import Path
from typing import Union

logger = logging.getLogger(__name__)

_MAXW = 1280  # downscale wide frames before sending to the VLM

_SCREEN_PROMPT = (
    "This is a screenshot of the user's computer screen. In 2-3 sentences, "
    "describe what they appear to be doing: the active app or website, what's "
    "on screen, any key text, errors, or what they seem to be working on. Be "
    "specific and concrete; don't narrate the desktop wallpaper or clock.")


def _to_path(image_or_path: Union[str, Path, "object"]) -> tuple[Path, bool]:
    """Return (png_path, is_temp). Accepts a PIL.Image or a path."""
    if isinstance(image_or_path, (str, Path)):
        return Path(image_or_path), False
    # assume PIL.Image
    img = image_or_path
    try:
        if img.mode != "RGB":
            img = img.convert("RGB")
        w, h = img.size
        if w > _MAXW:
            img = img.resize((_MAXW, int(h * _MAXW / w)))
    except Exception:  # noqa: BLE001
        pass
    out = Path(tempfile.gettempdir()) / f"zara-vis-{uuid.uuid4().hex}.png"
    img.save(out)
    return out, True


def describe_screen(image_or_path, prompt: str = _SCREEN_PROMPT) -> str:
    try:
        from tools.video_tools import describe_image
    except Exception as e:  # noqa: BLE001
        logger.warning("vision: describe_image unavailable: %s", e)
        return ""
    path, is_temp = _to_path(image_or_path)
    try:
        return describe_image(path, prompt) or ""
    finally:
        if is_temp:
            try:
                path.unlink()
            except OSError:
                pass


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    import screen
    img = None
    cap = screen.ScreenCapturer()
    if cap.start():
        img = cap.grab()
    print(describe_screen(img) if img else "(no frame)")
