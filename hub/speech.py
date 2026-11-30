"""Speech to text and text to speech through Gemini."""
from google import genai
from google.genai import types

import config
from audio import pcm_to_wav

TTS_RATE = 24000  # Gemini TTS returns 24 kHz, 16-bit mono PCM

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


def synthesize(text: str) -> tuple[bytes, int]:
    """Turn text into 16-bit mono PCM. Returns (pcm, sample_rate)."""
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
