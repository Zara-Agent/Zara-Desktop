"""stt.py — offline voice input for the orb (vosk / faster-whisper + mic).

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
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
import wave

logger = logging.getLogger("zara-orb.stt")

MODEL_PATH = os.environ.get(
    "VOSK_MODEL_PATH", os.path.expanduser("~/.zara-orb/vosk-model"))
_model = None

# Preferred engine: faster-whisper (accuracy + multilingual/Hinglish) when
# installed, else vosk. Override with STT_BACKEND=whisper|vosk.
STT_BACKEND = os.environ.get("STT_BACKEND", "auto").lower()
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "base")  # tiny/base/small/medium
_whisper = None

RATE = 16000                       # both engines want 16 kHz mono s16
_FRAME = 2048                      # ~64 ms of audio per read (1024 samples)

# ── endpointing knobs (tunable via env) ──────────────────────────────────────
_SILENCE_END = float(os.environ.get("STT_SILENCE_END", "0.7"))   # trailing quiet → stop
_MAX_UTTER = float(os.environ.get("STT_MAX_SECONDS", "15"))      # hard cap on one turn
_VAD_FACTOR = float(os.environ.get("STT_VAD_FACTOR", "2.6"))     # speech = factor×noise floor
_NOISE_CEIL = 350.0   # cap the learned floor so talking-immediately can't poison it
_VAD_FLOOR = 180.0    # absolute min threshold (quiet mics)


def _has_whisper() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def _has_vosk() -> bool:
    try:
        import vosk  # noqa: F401
        return os.path.isdir(MODEL_PATH)
    except Exception:  # noqa: BLE001
        return False


def _engine() -> str:
    """Resolve which STT engine to use given STT_BACKEND + what's installed."""
    if STT_BACKEND == "whisper":
        return "whisper" if _has_whisper() else "none"
    if STT_BACKEND == "vosk":
        return "vosk" if _has_vosk() else "none"
    if _has_whisper():
        return "whisper"
    if _has_vosk():
        return "vosk"
    return "none"


def available() -> tuple[bool, str]:
    eng = _engine()
    if eng == "none":
        return False, ("voice input needs faster-whisper (recommended) or vosk — "
                       "`pip install --user --break-system-packages faster-whisper` "
                       "(see stt.py).")
    if not (shutil.which("pw-record") or shutil.which("arecord")):
        return False, "no mic recorder (pw-record / arecord) found."
    return True, ""


def warm() -> bool:
    """Preload the active model so the FIRST utterance isn't slow (the model
    load — vosk graph / whisper weights — is the big one-time cost). Call from a
    background thread at startup. Best-effort; returns True if a model is ready."""
    eng = _engine()
    if eng == "none":
        return False
    try:
        if eng == "whisper":
            return _load_whisper() is not None
        return _load_vosk() is not None
    except Exception as e:  # noqa: BLE001
        logger.info("stt warm skipped: %s", e)
        return False


# ── model loaders (cached) ────────────────────────────────────────────────────
def _load_whisper():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        _whisper = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    return _whisper


def _load_vosk():
    global _model
    if _model is None:
        import vosk
        vosk.SetLogLevel(-1)
        _model = vosk.Model(MODEL_PATH)
    return _model


# ── transcription (operates on a raw PCM buffer — no temp file needed) ─────────
def _transcribe(pcm: bytes, eng: str) -> str:
    if not pcm:
        return ""
    if eng == "whisper":
        import numpy as np
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        # vad_filter trims silence → faster + more accurate; beam_size=1 for speed.
        segments, _info = _load_whisper().transcribe(
            audio, beam_size=1, vad_filter=True, condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments).strip()
    # vosk: feed the buffer through the streaming recognizer in frames
    import vosk
    rec = vosk.KaldiRecognizer(_load_vosk(), RATE)
    parts = []
    for i in range(0, len(pcm), 8000):
        if rec.AcceptWaveform(pcm[i:i + 8000]):
            parts.append(json.loads(rec.Result()).get("text", ""))
    parts.append(json.loads(rec.FinalResult()).get("text", ""))
    return " ".join(p for p in parts if p).strip()


# ── live capture with energy-based endpointing ────────────────────────────────
def _capture_utterance(start_timeout: float) -> bytes | None:
    """Stream raw PCM from the mic and stop when the speaker pauses.

    Returns the captured PCM (16k mono s16), or None if raw streaming isn't
    available (caller should fall back to fixed-length recording). Returns b""
    if streaming worked but no speech was detected within `start_timeout`."""
    if not (shutil.which("arecord")):
        return None
    try:
        import numpy as np
    except Exception:  # noqa: BLE001
        return None

    cmd = ["arecord", "-q", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw", "-"]
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except Exception as e:  # noqa: BLE001
        logger.info("raw capture unavailable (%s) — using fixed recording", e)
        return None

    buf = bytearray()
    noise = 0.0          # running estimate of the ambient noise floor (RMS)
    calib = 0            # frames seen so far during calibration
    CALIB_FRAMES = 6     # ~0.4s to learn the room before judging speech
    speech = False
    # Endpointing is measured in AUDIO time (seconds of samples consumed), not
    # wall-clock — so it's correct regardless of how fast the pipe delivers.
    audio_t = 0.0        # total audio captured so far (s)
    silence_run = 0.0    # trailing silence since the last voiced frame (s)
    carry = b""          # leftover odd byte (pipe reads don't honour 2-byte samples)
    import select
    fd = p.stdout.fileno()
    # Wall-clock safety net: if the recorder STALLS (device busy / no data, never
    # EOFs) the audio-time counters never advance, so cap real time too.
    deadline = time.monotonic() + start_timeout + _MAX_UTTER + 2.0
    try:
        while True:
            if audio_t > _MAX_UTTER:                   # hard cap (audio time)
                break
            if not speech and audio_t > start_timeout:  # gave up waiting for speech
                break
            if time.monotonic() > deadline:            # recorder stalled → bail
                logger.info("stt capture timed out (recorder produced no audio)")
                break
            ready, _, _ = select.select([fd], [], [], 0.3)
            if not ready:                              # no data yet — re-check timeouts
                continue
            chunk = os.read(fd, _FRAME)                # returns what's available (no block)
            if not chunk:                              # recorder died / EOF
                break
            chunk = carry + chunk                      # align to whole 16-bit samples
            if len(chunk) & 1:
                carry, chunk = chunk[-1:], chunk[:-1]
            else:
                carry = b""
            if not chunk:
                continue
            samples = np.frombuffer(chunk, dtype=np.int16)
            if samples.size == 0:
                continue
            audio_t += samples.size / RATE
            rms = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2)))
            if calib < CALIB_FRAMES:                   # learn the noise floor
                sample = min(rms, _NOISE_CEIL)         # capped so speech can't poison it
                noise = sample if calib == 0 else (noise * 0.7 + sample * 0.3)
                calib += 1
            thresh = max(noise * _VAD_FACTOR, _VAD_FLOOR)
            if rms >= thresh:
                speech = True
                silence_run = 0.0
                buf += chunk
            elif speech:
                silence_run += samples.size / RATE
                buf += chunk                           # keep trailing audio …
                if silence_run > _SILENCE_END:         # … until the pause is long enough
                    break
    finally:
        try:
            p.terminate(); p.wait(timeout=1)
        except Exception:  # noqa: BLE001
            try: p.kill()
            except Exception: pass
    return bytes(buf)


# ── fixed-length fallback (no raw streaming: write a WAV, then transcribe) ─────
def _record_wav(seconds: int, wav_path: str) -> None:
    if shutil.which("pw-record"):
        cmd = ["pw-record", "--rate", str(RATE), "--channels", "1",
               "--format", "s16", wav_path]
    else:
        cmd = ["arecord", "-q", "-f", "S16_LE", "-r", str(RATE), "-c", "1", wav_path]
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(max(1, int(seconds)))
    p.terminate()
    try:
        p.wait(timeout=2)
    except Exception:  # noqa: BLE001
        p.kill()


def _pcm_from_wav(path: str) -> bytes:
    with wave.open(path, "rb") as wf:
        return wf.readframes(wf.getnframes())


def listen(seconds: int = 6) -> dict:
    """Capture a spoken turn and transcribe it. With live capture, `seconds` is
    how long to wait for you to START talking; once you do, it records until you
    pause (then transcribes immediately). Returns {status, text, engine}."""
    ok, why = available()
    if not ok:
        return {"status": "error", "message": why}
    eng = _engine()
    try:
        pcm = _capture_utterance(float(seconds))
        if pcm is not None:                            # live streaming worked
            if not pcm:
                return {"status": "nospeech", "text": "", "engine": eng,
                        "message": "didn't catch any speech"}
            return {"status": "ok", "text": _transcribe(pcm, eng), "engine": eng}
        # fall back to fixed-length WAV recording
        fd, wav = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        try:
            _record_wav(seconds, wav)
            return {"status": "ok", "text": _transcribe(_pcm_from_wav(wav), eng),
                    "engine": eng}
        finally:
            try: os.unlink(wav)
            except Exception: pass  # noqa: BLE001
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}
