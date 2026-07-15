# `vision.py`

*76 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
vision.py — turn a screen frame into a text description.

Thin wrapper over the repo's ``tools.video_tools.describe_image`` (which calls
the local Ollama VISION_MODEL with a gemma fallback). We downscale the frame
first — a 1920x1080 PNG is needlessly large for a screen-context description
and slows the VLM down.

    desc = describe_screen(pil_image_or_path)   # -> str ("" on failure)

Requires the repo root on PYTHONPATH (run.sh handles that). Degrades to "" if
the repo / Ollama isn't importable so the orb still runs.
```

## What it uses

Other code this file pulls in:

`__future__`, `logging`, `pathlib`, `tempfile`, `typing`, `uuid`

## Settings it defines

`_MAXW`, `_SCREEN_PROMPT`

## Jobs (functions) it defines

- `_to_path(image_or_path: Union[str, Path, 'object'])` — Return (png_path, is_temp).
- `describe_screen(image_or_path, prompt: str=_SCREEN_PROMPT)`
