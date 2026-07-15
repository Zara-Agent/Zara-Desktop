# `voice_out.py`

*290 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
voice_out.py — speak Zara's replies aloud (edge-tts -> audio playback).

Reuses the repo's voice config (VOICE_NAME / VOICE_RATE / VOICE_PITCH). edge-tts
synthesizes an mp3; we play it via GStreamer (already present for screen.py).
Everything is best-effort: if edge-tts isn't installed the call is a no-op and
the orb just shows the speech bubble.

    speak(text)            # blocking synth+play; call from a worker thread
    speak_async(text)      # fire-and-forget on a daemon thread
    is_available()         # True if edge-tts is importable
    warm()                 # preload the (kokoro) model so the first reply is fast

Streaming: speak() splits the reply into sentence chunks and runs a
producer/consumer pipeline — it synthesizes chunk N+1 while chunk N is already
playing — so she starts talking after just the first sentence instead of waiting
for the whole reply to synthesize.
```

## What it uses

Other code this file pulls in:

`__future__`, `logging`, `os`, `pathlib`, `queue`, `re`, `tempfile`, `threading`, `uuid`

## Settings it defines

`_PLAYBACK_LOCK`, `PHONE_TTS_URL`, `_KK`, `KOKORO_MODEL`, `KOKORO_VOICES`, `KOKORO_VOICE`, `KOKORO_LANG`

## Jobs (functions) it defines

- `_has_kokoro()`
- `_ensure_kokoro()`
- `warm()` — Preload the active model (the ~325MB kokoro onnx is the big one-time cost) so the FIRST reply isn't slow.
- `list_voices()` — All Kokoro voice names (af_=US female, am_=US male, bf/bm_=British, hf/hm_=Hindi, …).
- `get_voice()`
- `set_voice(name: str)`
- `_synth_kokoro(text: str, out: Path)` — Synthesize with kokoro-onnx -> wav at `out`.
- `_has_edge()`
- `is_available()`
- `_synth_phone(text: str, out: Path)` — Synthesize via the phone's voice system -> audio file at `out`.
- `_voice_cfg()`
- `_synth(text: str, out: Path)`
- `_play(path: Path)`
- `_split_chunks(text: str, min_len: int=60, max_len: int=240)` — Split a reply into speakable chunks: break on sentence boundaries, merge fragments shorter than `min_len` (so prosody isn't choppy), and hard-wrap anything longer than `max_len` at a word boundary.
- `_speak_streaming(text: str, synth_one, suffix: str)` — Pipeline TTS: a producer thread synthesizes chunk N+1 (each to its own temp file) while this thread plays chunk N — so audio starts after just the first sentence.
- `speak(text: str)`
- `speak_async(text: str)`
