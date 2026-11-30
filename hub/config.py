"""Settings loaded from hub/.env."""
import os
from pathlib import Path

from dotenv import load_dotenv

HUB_DIR = Path(__file__).resolve().parent
load_dotenv(HUB_DIR / ".env")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
AGENT_MODEL = os.getenv("AGENT_MODEL", "gemini-3.8-flash")
STT_MODEL = os.getenv("STT_MODEL", "gemini-3.8-flash")
TTS_MODEL = os.getenv("TTS_MODEL", "gemini-2.5-flash-preview-tts")
TTS_VOICE = os.getenv("TTS_VOICE", "Kore")
# Text to speech: "gemini" (falls back to macOS if the TTS model is unavailable) or "macos".
TTS_ENGINE = os.getenv("TTS_ENGINE", "gemini").lower()
MACOS_VOICE = os.getenv("MACOS_VOICE", "")  # e.g. "Samantha"; empty = system default voice
# Model for the web_search tool (Google Search grounding); empty = AGENT_MODEL.
SEARCH_MODEL = os.getenv("SEARCH_MODEL", "")

HUB_HOST = os.getenv("HUB_HOST", "0.0.0.0")
HUB_PORT = int(os.getenv("HUB_PORT", "8765"))

DATA_DIR = HUB_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

# Audio format shared with the Charm firmware.
CHARM_RATE = 16000  # Hz, 16-bit signed, mono

# Wake word ("Hey Mel") and end-of-speech detection, see wake.py.
WAKE_PHRASE = os.getenv("WAKE_PHRASE", "hey mel")
WAKE_THRESHOLD = float(os.getenv("WAKE_THRESHOLD", "300"))  # RMS; below this is silence
END_SILENCE_S = float(os.getenv("END_SILENCE_S", "1.0"))  # silence that closes a question

# Notion: internal integration token and the parent page shared with it. See docs/AI.md.
NOTION_TOKEN = os.getenv("NOTION_TOKEN", "")
NOTION_PARENT_PAGE_ID = os.getenv("NOTION_PARENT_PAGE_ID", "")
NOTION_VERSION = os.getenv("NOTION_VERSION", "2022-06-28")


def require_key() -> None:
    if not GEMINI_API_KEY:
        raise SystemExit("GEMINI_API_KEY is missing. Copy hub/.env.example to hub/.env and add your key.")
