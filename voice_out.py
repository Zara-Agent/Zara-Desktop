"""voice_out.py — speak Zara's replies aloud (edge-tts -> audio playback).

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
"""
from __future__ import annotations

import logging
import os
import queue
import re
import tempfile
import threading
import uuid
from pathlib import Path

logger = logging.getLogger(__name__)

_PLAYBACK_LOCK = threading.Lock()  # serialize all _play() calls


# Zara's REAL voice = edge-tts en-IE-EmilyNeural. Use it locally if edge-tts is
# installed here; otherwise route the text to the PHONE's voice system (which
# has edge-tts + the same config) and play the audio it sends back. No robotic
# fallback — it's her voice or nothing.
PHONE_TTS_URL = os.environ.get("ZARA_TTS_URL", "http://192.168.0.2:8078/tts")

# Kokoro: a high-quality local neural TTS (kokoro-onnx — torch-free, works on
# Python 3.13). Preferred when the model files are present; otherwise falls back
# to edge-tts, then the phone's voice. Override the voice with KOKORO_VOICE.
_KK = os.path.expanduser("~/.zara-orb/kokoro")
KOKORO_MODEL = os.environ.get("KOKORO_MODEL", f"{_KK}/kokoro-v1.0.onnx")
KOKORO_VOICES = os.environ.get("KOKORO_VOICES", f"{_KK}/voices-v1.0.bin")
KOKORO_VOICE = os.environ.get("KOKORO_VOICE", "af_heart")
KOKORO_LANG = os.environ.get("KOKORO_LANG", "en-us")
_kokoro = None


def _has_kokoro() -> bool:
    try:
        import kokoro_onnx  # noqa: F401
        import soundfile  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return os.path.isfile(KOKORO_MODEL) and os.path.isfile(KOKORO_VOICES)


def _ensure_kokoro():
    global _kokoro
    if _kokoro is None and _has_kokoro():
        from kokoro_onnx import Kokoro
        _kokoro = Kokoro(KOKORO_MODEL, KOKORO_VOICES)
    return _kokoro


def warm() -> bool:
    """Preload the active model (the ~325MB kokoro onnx is the big one-time cost)
    so the FIRST reply isn't slow. Best-effort; call from a startup thread."""
    try:
        if _has_kokoro():
            return _ensure_kokoro() is not None
    except Exception as e:  # noqa: BLE001
        logger.info("tts warm skipped: %s", e)
    return False


def list_voices() -> list[str]:
    """All Kokoro voice names (af_=US female, am_=US male, bf/bm_=British,
    hf/hm_=Hindi, …). Empty if Kokoro isn't available."""
    try:
        k = _ensure_kokoro()
        if k is not None:
            v = k.get_voices() if hasattr(k, "get_voices") else list(getattr(k, "voices", {}).keys())
            return sorted(v)
    except Exception as e:  # noqa: BLE001
        logger.info("list_voices failed: %s", e)
    return []


def get_voice() -> str:
    return KOKORO_VOICE


def set_voice(name: str) -> bool:
    global KOKORO_VOICE
    if name and name in (list_voices() or [name]):
        KOKORO_VOICE = name
        return True
    return False


def _synth_kokoro(text: str, out: Path) -> bool:
    """Synthesize with kokoro-onnx -> wav at `out`. Returns True on success."""
    try:
        import soundfile as sf
        from kokoro_onnx import Kokoro
        global _kokoro
        if _kokoro is None:
            _kokoro = Kokoro(KOKORO_MODEL, KOKORO_VOICES)
        samples, sr = _kokoro.create(text, voice=KOKORO_VOICE, speed=1.0,
                                     lang=KOKORO_LANG)
        sf.write(str(out), samples, sr)
        return out.exists() and out.stat().st_size > 200
    except Exception as e:  # noqa: BLE001
        logger.warning("voice_out: kokoro synth failed: %s", e)
        return False


def _has_edge() -> bool:
    try:
        import edge_tts  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def is_available() -> bool:
    return True  # local edge-tts or the phone's voice system


def _synth_phone(text: str, out: Path) -> bool:
    """Synthesize via the phone's voice system -> audio file at `out`."""
    try:
        import requests
        r = requests.post(PHONE_TTS_URL, json={"text": text}, timeout=30)
        if r.status_code != 200 or not r.content:
            logger.info("voice_out: phone TTS %s", r.status_code)
            return False
        out.write_bytes(r.content)
        return out.exists() and out.stat().st_size > 200
    except Exception as e:  # noqa: BLE001
        logger.info("voice_out: phone TTS unreachable (%s)", e)
        return False


def _voice_cfg() -> tuple[str, str, str]:
    try:
        from core.config import VOICE_NAME, VOICE_RATE, VOICE_PITCH
        return VOICE_NAME, VOICE_RATE, VOICE_PITCH
    except Exception:  # noqa: BLE001
        return "en-IE-EmilyNeural", "+0%", "+0Hz"


def _synth(text: str, out: Path) -> bool:
    try:
        import asyncio
        import edge_tts
        name, rate, pitch = _voice_cfg()
        async def go():
            comm = edge_tts.Communicate(text, voice=name, rate=rate, pitch=pitch)
            await comm.save(str(out))
        asyncio.run(go())
        return out.exists() and out.stat().st_size > 200
    except Exception as e:  # noqa: BLE001
        logger.warning("voice_out: synth failed: %s", e)
        return False


def _play(path: Path) -> None:
    # Prefer GStreamer (already a dependency); fall back to CLI players.
    try:
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst, GLib
        Gst.init(None)
        player = Gst.ElementFactory.make("playbin", "player")
        player.set_property("uri", GLib.filename_to_uri(str(path), None))
        player.set_state(Gst.State.PLAYING)
        bus = player.get_bus()
        bus.timed_pop_filtered(
            Gst.CLOCK_TIME_NONE, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        player.set_state(Gst.State.NULL)
        return
    except Exception as e:  # noqa: BLE001
        logger.debug("voice_out: gst playback failed (%s); trying CLI", e)
    import shutil
    import subprocess
    for p in ("ffplay", "mpv", "paplay", "aplay"):
        if shutil.which(p):
            args = [p, str(path)]
            if p == "ffplay":
                args = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)]
            subprocess.run(args, capture_output=True)
            return


def _split_chunks(text: str, min_len: int = 60, max_len: int = 240) -> list[str]:
    """Split a reply into speakable chunks: break on sentence boundaries, merge
    fragments shorter than `min_len` (so prosody isn't choppy), and hard-wrap
    anything longer than `max_len` at a word boundary."""
    text = " ".join(text.split())
    if not text:
        return []
    parts = re.split(r"(?<=[.!?।…])\s+", text)
    chunks: list[str] = []
    cur = ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if not cur:
            cur = p
        elif len(cur) < min_len:
            cur = cur + " " + p
        else:
            chunks.append(cur)
            cur = p
        while len(cur) > max_len:                      # hard-wrap an over-long run
            cut = cur.rfind(" ", 0, max_len)
            if cut <= 0:
                cut = max_len
            chunks.append(cur[:cut].strip())
            cur = cur[cut:].strip()
    if cur:
        chunks.append(cur)
    return chunks


def _speak_streaming(text: str, synth_one, suffix: str) -> bool:
    """Pipeline TTS: a producer thread synthesizes chunk N+1 (each to its own
    temp file) while this thread plays chunk N — so audio starts after just the
    first sentence. Returns True once anything was spoken."""
    chunks = _split_chunks(text)
    if not chunks:
        return False
    q: queue.Queue = queue.Queue(maxsize=4)

    def produce():
        try:
            for ch in chunks:
                out = Path(tempfile.gettempdir()) / f"zara-tts-{uuid.uuid4().hex}{suffix}"
                if synth_one(ch, out):
                    q.put(out)
                else:                                  # synth failed → stop early
                    break
        finally:
            q.put(None)                                # sentinel: no more audio

    threading.Thread(target=produce, daemon=True).start()
    spoke = False
    while True:
        out = q.get()
        if out is None:
            break
        try:
            with _PLAYBACK_LOCK:
                _play(out)
            spoke = True
        finally:
            try:
                os.remove(out)
            except OSError:
                pass
    return spoke


def speak(text: str) -> bool:
    if not text:
        return False
    # Preferred order: Kokoro (local neural) → edge-tts (her cloud voice) →
    # the phone's voice system. Never a robotic fallback. Each is streamed
    # sentence-by-sentence so she starts talking right away.
    if _has_kokoro() and _speak_streaming(text, _synth_kokoro, ".wav"):
        return True
    if _has_edge() and _speak_streaming(text, _synth, ".mp3"):
        return True
    return _speak_streaming(text, _synth_phone, ".ogg")   # phone fallback


def speak_async(text: str) -> None:
    threading.Thread(target=speak, args=(text,), daemon=True).start()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("edge-tts available:", is_available())
    speak("Hey Owner, this is Zara speaking from your desktop.")
