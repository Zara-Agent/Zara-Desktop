# `stt.py`

*286 lines · part of Zara Desktop (the orb)*

## What this file is for

This is what the file says about itself:

```text
stt.py — offline voice input for the orb (vosk / faster-whisper + mic).

`listen()` records the mic and returns the transcribed text. It captures audio
LIVE and stops as soon as you stop talking (energy-based endpointing) instead of
always recording a fixed number of seconds — so a 2-second command transcribes
in ~2s, not 6. Degrades honestly if no engine / model / recorder is present
(never returns fake text).

Pipeline:
  - capture : `arecord -t raw` streamed to a pipe (raw 16k mono s16), endpointed
              by a simple RMS voice-activity detector. Falls back to recording a
              fixed-length WAV (pw-record / arecord) if raw streaming is absent.
  - engine  : faster-whisper (accuracy + Hinglish) when installed, else vosk.

Setup (one-time):
    pip install --user --break-system-packages vosk        # or faster-whisper
    # small English vosk model (~40MB):
    mkdir -p ~/.zara-orb && cd ~/.zara-orb
    wget https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip
    unzip vosk-model-small-en-us-0.15.zip && mv vosk-model-small-en-us-0.15 vosk-model
```

## What it uses

Other code this file pulls in:

`__future__`, `json`, `logging`, `os`, `shutil`, `subprocess`, `tempfile`, `time`, `wave`

## Settings it defines

`MODEL_PATH`, `STT_BACKEND`, `WHISPER_MODEL`, `RATE`, `_FRAME`, `_SILENCE_END`, `_MAX_UTTER`, `_VAD_FACTOR`, `_NOISE_CEIL`, `_VAD_FLOOR`

## Jobs (functions) it defines

- `_has_whisper()`
- `_has_vosk()`
- `_engine()` — Resolve which STT engine to use given STT_BACKEND + what's installed.
- `available()`
- `warm()` — Preload the active model so the FIRST utterance isn't slow (the model load — vosk graph / whisper weights — is the big one-time cost).
- `_load_whisper()`
- `_load_vosk()`
- `_transcribe(pcm: bytes, eng: str)`
- `_capture_utterance(start_timeout: float)` — Stream raw PCM from the mic and stop when the speaker pauses.
- `_record_wav(seconds: int, wav_path: str)`
- `_pcm_from_wav(path: str)`
- `listen(seconds: int=6)` — Capture a spoken turn and transcribe it.
