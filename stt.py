"""stt.py — offline voice input for the orb (vosk + mic capture).

listen(seconds) records the mic and returns the transcribed text. Records via
pw-record (PipeWire) or arecord (ALSA), transcribes with vosk. Degrades honestly
if vosk / the model / a recorder isn't present (never returns fake text).

Setup (one-time):
    sudo apt install -y python3-pip
    pip install --user --break-system-packages vosk
    # small English model (~40MB):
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


def _transcribe_whisper(wav_path: str) -> str:
    global _whisper
    from faster_whisper import WhisperModel
    if _whisper is None:
        _whisper = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")
    segments, _info = _whisper.transcribe(wav_path, beam_size=1)
    return " ".join(s.text.strip() for s in segments).strip()


def _transcribe_vosk(wav_path: str) -> str:
    import vosk
    global _model
    if _model is None:
        vosk.SetLogLevel(-1)
        _model = vosk.Model(MODEL_PATH)
    wf = wave.open(wav_path, "rb")
    rec = vosk.KaldiRecognizer(_model, wf.getframerate())
    parts = []
    while True:
        data = wf.readframes(4000)
        if not data:
            break
        if rec.AcceptWaveform(data):
            parts.append(json.loads(rec.Result()).get("text", ""))
    parts.append(json.loads(rec.FinalResult()).get("text", ""))
    wf.close()
    return " ".join(p for p in parts if p).strip()


def _record(seconds: int, wav_path: str) -> None:
    if shutil.which("pw-record"):
        cmd = ["pw-record", "--rate", "16000", "--channels", "1",
               "--format", "s16", wav_path]
    else:
        cmd = ["arecord", "-q", "-f", "S16_LE", "-r", "16000", "-c", "1", wav_path]
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(max(1, int(seconds)))
    p.terminate()
    try:
        p.wait(timeout=2)
    except Exception:  # noqa: BLE001
        p.kill()


def listen(seconds: int = 6) -> dict:
    """Record `seconds` of mic audio and transcribe via the best available
    engine (faster-whisper > vosk). Returns {status, text, engine}."""
    ok, why = available()
    if not ok:
        return {"status": "error", "message": why}
    eng = _engine()
    fd, wav = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        _record(seconds, wav)
        text = _transcribe_whisper(wav) if eng == "whisper" else _transcribe_vosk(wav)
        return {"status": "ok", "text": text, "engine": eng}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "message": str(e)}
    finally:
        try:
            os.unlink(wav)
        except Exception:  # noqa: BLE001
            pass
