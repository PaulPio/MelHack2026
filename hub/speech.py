"""Speech to text through Gemini; text to speech through Gemini or the macOS voice."""
import logging
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

from google import genai
from google.genai import types

import config
from audio import pcm_to_wav

TTS_RATE = 24000  # Gemini TTS returns 24 kHz, 16-bit mono PCM

log = logging.getLogger("hub.speech")

_client: genai.Client | None = None


def client() -> genai.Client:
    global _client
    if _client is None:
        config.require_key()
        _client = genai.Client(api_key=config.GEMINI_API_KEY)
    return _client


def transcribe(pcm: bytes, rate: int) -> str:
    """Turn 16-bit mono PCM into text. Returns "" when nothing was said."""
    wav = pcm_to_wav(pcm, rate)
    resp = client().models.generate_content(
        model=config.STT_MODEL,
        contents=[
            "Transcribe this speech exactly. Reply with only the transcript. "
            "If there is no speech, reply with nothing.",
            types.Part.from_bytes(data=wav, mime_type="audio/wav"),
        ],
    )
    return (resp.text or "").strip()


_gemini_tts_failed = False


def synthesize(text: str) -> tuple[bytes, int]:
    """Turn text into 16-bit mono PCM. Returns (pcm, sample_rate).

    Uses Gemini TTS (TTS_ENGINE=gemini, the default). If that model is not available on the
    key, or TTS_ENGINE=macos, falls back to the macOS `say` voice when the hub runs on a Mac.
    """
    global _gemini_tts_failed
    engine = config.TTS_ENGINE
    if engine == "macos" or (_gemini_tts_failed and _macos_tts_available()):
        return _synthesize_macos(text)
    try:
        return _synthesize_gemini(text)
    except Exception as exc:
        if not _macos_tts_available():
            raise
        _gemini_tts_failed = True
        log.warning("Gemini TTS failed (%s); using the macOS voice from now on", str(exc)[:120])
        return _synthesize_macos(text)


def _macos_tts_available() -> bool:
    return sys.platform == "darwin" and shutil.which("say") is not None


def _synthesize_macos(text: str) -> tuple[bytes, int]:
    """macOS `say`, written straight to 16 kHz 16-bit mono WAV (the Charm's format)."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "reply.wav"
        cmd = ["say", "-o", str(out), "--file-format=WAVE", f"--data-format=LEI16@{config.CHARM_RATE}"]
        if config.MACOS_VOICE:
            cmd += ["-v", config.MACOS_VOICE]
        subprocess.run(cmd + ["--", text], check=True, capture_output=True, timeout=60)
        with wave.open(str(out), "rb") as w:
            return w.readframes(w.getnframes()), w.getframerate()


def _synthesize_gemini(text: str) -> tuple[bytes, int]:
    resp = client().models.generate_content(
        model=config.TTS_MODEL,
        contents=text,
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=config.TTS_VOICE)
                )
            ),
        ),
    )
    part = resp.candidates[0].content.parts[0]
    return part.inline_data.data, TTS_RATE
