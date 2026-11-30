import unittest

import _bootstrap  # noqa: F401  (sys.path + dotenv stub)

from wake import WakeDetector, rms, strip_wake

CHUNK = 512 * 2  # 512 frames of 16-bit mono, 32 ms
QUIET = b"\x00\x00" * 512
LOUD = (b"\x10\x27" * 512)  # ~10000 amplitude


def chunks(pcm: bytes, n: int) -> list[bytes]:
    return [pcm] * n


class StubTranscriber:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def __call__(self, pcm):
        self.calls += 1
        return self.replies.pop(0) if self.replies else ""


def speak(detector, chunks_loud, chunks_quiet=40):
    events = []
    for c in chunks(LOUD, chunks_loud) + chunks(QUIET, chunks_quiet):
        events.extend(detector.feed(c))
    return events


class WakeTests(unittest.TestCase):
    def test_rms(self):
        self.assertEqual(rms(QUIET), 0.0)
        self.assertGreater(rms(LOUD), 300)

    def test_strip_wake(self):
        self.assertEqual(strip_wake("Hey Mel, what is in my email?"), "what is in my email?")
        self.assertEqual(strip_wake("hey, mel what time is it"), "what time is it")
        self.assertEqual(strip_wake("hey mel"), "")
        self.assertIsNone(strip_wake("what time is it"))

    def test_silence_is_never_transcribed(self):
        stub = StubTranscriber([])
        detector = WakeDetector(stub)
        events = []
        for c in chunks(QUIET, 200):
            events.extend(detector.feed(c))
        self.assertEqual(events, [])
        self.assertEqual(stub.calls, 0)

    def test_wake_then_command(self):
        stub = StubTranscriber(["Hey Mel.", "What is urgent in my email?"])
        detector = WakeDetector(stub)
        self.assertEqual(speak(detector, 3), [{"type": "wake"}])
        self.assertEqual(
            speak(detector, 3), [{"type": "command", "text": "What is urgent in my email?"}]
        )
        self.assertEqual(stub.calls, 2)

    def test_wake_and_command_together(self):
        stub = StubTranscriber(["Hey Mel, give me my daily brief."])
        detector = WakeDetector(stub)
        self.assertEqual(speak(detector, 3), [{"type": "command", "text": "give me my daily brief."}])

    def test_ignores_speech_without_wake(self):
        stub = StubTranscriber(["Just talking to my friend."])
        detector = WakeDetector(stub)
        self.assertEqual(speak(detector, 3), [])

    def test_ignores_audio_while_thinking(self):
        stub = StubTranscriber(["Hey Mel"])
        detector = WakeDetector(stub)
        detector.busy()
        self.assertEqual(speak(detector, 3), [])
        self.assertEqual(stub.calls, 0)

    def test_reset_returns_to_idle(self):
        detector = WakeDetector(StubTranscriber(["Hey Mel"]))
        detector.state = "awaiting_command"
        detector.reset()
        detector.state = "idle"
        self.assertEqual(detector.feed(QUIET), [])


if __name__ == "__main__":
    unittest.main()
