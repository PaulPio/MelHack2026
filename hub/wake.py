"""Hey Mel: hub-side wake word and end-of-speech detection.

The Charm streams audio continuously. This turns that stream into turns:
  1. an energy gate drops silence before any transcription call (cost and latency),
  2. a closed utterance is transcribed once,
  3. in idle state the transcript must contain the wake phrase; the words after it are the command,
  4. after a bare "Hey Mel" the next utterance is taken as the command,
  5. while a turn is running, incoming audio is ignored so the hub does not hear itself.

A closed utterance means `end_silence_s` of audio below the threshold.
"""
import re
from array import array

WAKE = re.compile(r"\b(?:hey|hi|hello)[\s,]+mel\b", re.I)


def rms(pcm: bytes) -> float:
    """Root-mean-square level of 16-bit mono PCM."""
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) // 2 * 2])
    if not samples:
        return 0.0
    return (sum(s * s for s in samples) / len(samples)) ** 0.5


def strip_wake(text: str) -> str | None:
    """The command after the wake phrase, '' for a bare wake, None when it is not there."""
    match = WAKE.search(text or "")
    if not match:
        return None
    # Drop the separator and any stray punctuation after the phrase, keep the question mark.
    return text[match.end():].lstrip(" ,.!?;:-").rstrip()


class WakeDetector:
    def __init__(
        self,
        transcribe,
        threshold: float = 300.0,
        end_silence_s: float = 1.0,
        max_utterance_s: float = 15.0,
        rate: int = 16000,
    ):
        self.transcribe = transcribe
        self.threshold = threshold
        self.end_silence_s = end_silence_s
        self.max_utterance_s = max_utterance_s
        self.rate = rate
        self.state = "idle"  # idle | awaiting_command | thinking
        self._buf = bytearray()
        self._silence_ms = 0.0
        self._peak = 0.0

    def feed(self, pcm: bytes) -> list[dict]:
        """Add audio; return events: {"type": "wake"} and {"type": "command", "text": ...}."""
        events: list[dict] = []
        if not pcm or self.state == "thinking":
            return events

        level = rms(pcm)
        self._buf.extend(pcm)
        self._peak = max(self._peak, level)
        self._silence_ms = self._silence_ms + self._chunk_ms(pcm) if level < self.threshold else 0.0

        closed = self._silence_ms >= self.end_silence_s * 1000
        too_long = len(self._buf) / (self.rate * 2) > self.max_utterance_s
        if not (closed or too_long):
            return events

        audio, peak = bytes(self._buf), self._peak
        self._buf.clear()
        self._silence_ms = 0.0
        self._peak = 0.0
        if peak < self.threshold:
            return events  # the energy gate: silence never reaches the speech API

        text = (self.transcribe(audio) or "").strip()
        if not text:
            return events
        return self._handle_text(text)

    def _handle_text(self, text: str) -> list[dict]:
        if self.state == "awaiting_command":
            self.state = "idle"
            return [{"type": "command", "text": text}]
        command = strip_wake(text)
        if command is None:
            return []
        if not command:
            self.state = "awaiting_command"
            return [{"type": "wake"}]
        return [{"type": "command", "text": command}]

    def busy(self) -> None:
        self.state = "thinking"
        self._buf.clear()
        self._silence_ms = 0.0
        self._peak = 0.0

    def reset(self) -> None:
        self.state = "idle"
        self._buf.clear()
        self._silence_ms = 0.0
        self._peak = 0.0

    def _chunk_ms(self, pcm: bytes) -> float:
        return len(pcm) / (self.rate * 2) * 1000
