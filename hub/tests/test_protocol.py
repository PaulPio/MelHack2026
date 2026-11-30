import asyncio
import json
import tempfile
import unittest
from http import HTTPStatus
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import _bootstrap  # noqa: F401  (sys.path + dotenv stub)

import config
import agent as agent_mod
from agent import Reply
import server
from tools import confirm, email, notes


LOUD = b"\x10\x27" * 512  # 32 ms of ~10000 amplitude at 16 kHz mono 16-bit
QUIET = b"\x00\x00" * 512  # 32 ms of silence at 16 kHz mono 16-bit
PCM_HALF_SEC_16K = b"\x20\x00" * 8000  # 0.5 s at 16 kHz
SYNTH_PCM_24K = b"\x40\x00" * 1200  # 50 ms at 24 kHz


class FakeWS:
    """In-memory WebSocket connection for deterministic protocol tests."""

    def __init__(self, path: str, incoming=None, remote_address=("127.0.0.1", 50000)):
        self.request = SimpleNamespace(path=path)
        self.remote_address = remote_address
        self._queue: asyncio.Queue = asyncio.Queue()
        for item in incoming or []:
            self._queue.put_nowait(item)
        self.sent: list = []
        self.closed = False
        self.close_code = None
        self.close_reason = None

    def push(self, *items) -> None:
        for item in items:
            self._queue.put_nowait(item)

    def finish(self) -> None:
        self._queue.put_nowait(None)

    def __aiter__(self):
        return self

    async def __anext__(self):
        item = await self._queue.get()
        if item is None:
            raise StopAsyncIteration
        return item

    async def send(self, data) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = True
        self.close_code = code
        self.close_reason = reason


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old_data_dir = config.DATA_DIR
        self._old_gate = confirm.gate
        config.DATA_DIR = Path(self.tmp.name)
        email.reset_cache()
        confirm.gate = agent_mod.gate
        confirm.gate.clear()
        confirm.gate.last_text = ""

        # Block any accidental Gemini cloud call in tests unless explicitly mocked.
        self._client_patch = mock.patch(
            "agent.client",
            side_effect=AssertionError("Cloud Gemini client must not be called in protocol tests"),
        )
        self._speech_patch = mock.patch(
            "speech.client",
            side_effect=AssertionError("Cloud speech client must not be called in protocol tests"),
        )
        self._client_patch.start()
        self._speech_patch.start()

        server.bus.attach(asyncio.get_running_loop())
        server.bus.clients.clear()
        server.bus.history.clear()
        server.bus.state = {"charm_connected": False, "status": "Idle", "lcd": ["Charm", ""]}
        server.charms.clear()
        server.detectors.clear()
        server.clips.clear()
        server.next_clip_id = 0

    async def asyncTearDown(self):
        self._speech_patch.stop()
        self._client_patch.stop()
        confirm.gate.clear()
        confirm.gate.last_text = ""
        confirm.gate = self._old_gate
        server.bus.clients.clear()
        server.charms.clear()
        server.detectors.clear()
        server.clips.clear()
        config.DATA_DIR = self._old_data_dir
        self.tmp.cleanup()

    def _request(self, path: str, upgrade: str = ""):
        headers = {"Upgrade": upgrade} if upgrade else {}
        return SimpleNamespace(path=path, headers=headers)

    async def test_charm_continuous_wake_and_command_flow(self):
        transcripts = ["Hey Mel", "What is my brief?"]

        def fake_transcribe(pcm: bytes, rate: int) -> str:
            self.assertEqual(rate, config.CHARM_RATE)
            return transcripts.pop(0) if transcripts else ""

        def fake_ask(text: str) -> Reply:
            self.assertEqual(text, "What is my brief?")
            return Reply(headline="3 unread emails", speech="You have three unread emails.")

        def fake_synth(text: str):
            self.assertEqual(text, "You have three unread emails.")
            return SYNTH_PCM_24K, 24000

        utterance = [LOUD] * 3 + [QUIET] * 35
        ws = FakeWS("/charm", incoming=utterance + utterance + [None])

        with (
            mock.patch.object(server, "transcribe", side_effect=fake_transcribe),
            mock.patch.object(server.agent, "ask", side_effect=fake_ask),
            mock.patch.object(server, "synthesize", side_effect=fake_synth),
        ):
            await server.router(ws)

        text_frames = [json.loads(m) for m in ws.sent if isinstance(m, str)]
        binary_frames = [m for m in ws.sent if isinstance(m, bytes)]
        self.assertTrue(any(m.get("type") == "status" and m.get("text") == "Listening..." for m in text_frames))
        self.assertTrue(any(m.get("type") == "say" and m.get("text") == "3 unread emails" for m in text_frames))
        self.assertTrue(any(m.get("type") == "done" for m in text_frames))
        self.assertGreater(len(binary_frames), 0)
        self.assertEqual(server.next_clip_id, 1)
        self.assertFalse(server.bus.state["charm_connected"])

    async def test_charm_legacy_start_binary_end_flow(self):
        seen = {}

        def fake_transcribe(pcm: bytes, rate: int) -> str:
            seen["pcm_len"] = len(pcm)
            seen["rate"] = rate
            return "Check battery notes"

        ws = FakeWS(
            "/charm",
            incoming=[
                json.dumps({"type": "start", "rate": 16000}),
                PCM_HALF_SEC_16K,
                json.dumps({"type": "end"}),
                None,
            ],
        )

        with (
            mock.patch.object(server, "transcribe", side_effect=fake_transcribe),
            mock.patch.object(
                server.agent,
                "ask",
                return_value=Reply(headline="Battery OK", speech="Battery notes look good."),
            ),
            mock.patch.object(server, "synthesize", return_value=(SYNTH_PCM_24K, 24000)),
        ):
            await server.router(ws)

        self.assertEqual(seen, {"pcm_len": len(PCM_HALF_SEC_16K), "rate": 16000})
        history_types = [e["type"] for e in server.bus.history]
        self.assertIn("heard", history_types)
        self.assertIn("reply", history_types)

    async def test_ui_typed_and_browser_mic_and_audio_clip_routes(self):
        ui = FakeWS(
            "/ui",
            incoming=[
                json.dumps({"type": "ask", "text": "Save a note", "speak": True}),
                json.dumps({"type": "start", "rate": 48000}),
                b"\x10\x00" * 24000,  # 0.5 s at 48 kHz
                json.dumps({"type": "end", "speak": True}),
                None,
            ],
        )

        asked = []
        rates = []

        def fake_transcribe(pcm: bytes, rate: int) -> str:
            rates.append((len(pcm), rate))
            return "Read my notes"

        def fake_ask(text: str) -> Reply:
            asked.append(text)
            server.on_tool("save_note", {"text": text}, {"saved": True})
            return Reply(headline=f"Done: {text}"[:32], speech=f"Completed {text}.")

        with (
            mock.patch.object(server, "transcribe", side_effect=fake_transcribe),
            mock.patch.object(server.agent, "ask", side_effect=fake_ask),
            mock.patch.object(server, "synthesize", return_value=(SYNTH_PCM_24K, 24000)),
        ):
            await server.router(ui)
            await asyncio.sleep(0)

        self.assertEqual(asked, ["Save a note", "Read my notes"])
        self.assertEqual(rates, [(48000, 48000)])
        first_msg = json.loads(ui.sent[0])
        self.assertEqual(first_msg["type"], "snapshot")

        # Verify audio clip route and MAX_CLIPS eviction.
        wav_resp = server.process_request(None, self._request("/api/audio/1.wav"))
        self.assertEqual(wav_resp.status_code, HTTPStatus.OK.value)
        self.assertTrue(wav_resp.body.startswith(b"RIFF"))

        for _ in range(server.MAX_CLIPS + 2):
            server.store_clip(b"RIFFfake")
        old_resp = server.process_request(None, self._request("/api/audio/1.wav"))
        self.assertEqual(old_resp.status_code, HTTPStatus.NOT_FOUND.value)
        latest_resp = server.process_request(
            None, self._request(f"/api/audio/{server.next_clip_id}.wav")
        )
        self.assertEqual(latest_resp.status_code, HTTPStatus.OK.value)

    async def test_malformed_json_and_bounds_hardening(self):
        seen = {}

        def fake_transcribe(pcm: bytes, rate: int) -> str:
            seen["len"] = len(pcm)
            seen["rate"] = rate
            return "Bounded input"

        oversized_chunk = b"\x01\x00" * (server.MIN_SAMPLE_RATE * server.MAX_RECORDING_SECONDS + 5000)
        ui = FakeWS(
            "/ui",
            incoming=[
                "{not-valid-json",
                json.dumps(["not", "an", "object"]),
                json.dumps({"type": "end"}),  # ignored when not recording
                json.dumps({"type": "start", "rate": "not-a-number"}),
                b"\x01",  # too short + odd byte
                json.dumps({"type": "end", "speak": False}),
                json.dumps({"type": "start", "rate": 100}),  # clamped to MIN_SAMPLE_RATE
                oversized_chunk,
                json.dumps({"type": "end", "speak": False}),
                None,
            ],
        )

        with (
            mock.patch.object(server, "transcribe", side_effect=fake_transcribe),
            mock.patch.object(
                server.agent,
                "ask",
                return_value=Reply(headline="Bounded", speech="Handled bounded input."),
            ),
        ):
            await server.router(ui)

        self.assertEqual(seen["rate"], server.MIN_SAMPLE_RATE)
        self.assertEqual(
            seen["len"],
            server.MIN_SAMPLE_RATE * 2 * server.MAX_RECORDING_SECONDS,
        )
        errors = [e for e in server.bus.history if e["type"] == "error"]
        self.assertTrue(any("Too short" in e["text"] for e in errors))

    async def test_playback_suppresses_wake_detector_across_turns(self):
        """While a turn is speaking, wake detectors must ignore incoming speaker-bleed audio."""
        transcribe_calls = 0

        def fake_transcribe(pcm: bytes, rate: int) -> str:
            nonlocal transcribe_calls
            transcribe_calls += 1
            return "Hey Mel do something else"

        charm_ready = asyncio.Event()
        release_charm = asyncio.Event()
        charm_ws = FakeWS("/charm")

        async def drive_charm():
            task = asyncio.create_task(server.router(charm_ws))
            while not server.detectors:
                await asyncio.sleep(0.005)
            charm_ready.set()
            await release_charm.wait()
            charm_ws.finish()
            await task

        def fake_synth(text: str):
            # Feed loud wake-like audio into the active detector during TTS playback.
            for det in list(server.detectors):
                for _ in range(3):
                    det.feed(LOUD)
                for _ in range(35):
                    det.feed(QUIET)
            return SYNTH_PCM_24K, 24000

        with (
            mock.patch.object(server, "transcribe", side_effect=fake_transcribe),
            mock.patch.object(
                server.agent,
                "ask",
                return_value=Reply(headline="Speaking now", speech="Testing speaker suppression."),
            ),
            mock.patch.object(server, "synthesize", side_effect=fake_synth),
        ):
            charm_driver = asyncio.create_task(drive_charm())
            await charm_ready.wait()
            await server.run_turn("Hello", source="typed", speak=True)
            release_charm.set()
            await charm_driver

        self.assertEqual(transcribe_calls, 0)

    async def test_email_confirmation_preserved_through_turn(self):
        draft = email.draft_email("sam@team.example", "Demo", "Ready at 15:00.")
        self.assertFalse((config.DATA_DIR / "outbox.jsonl").exists())

        await server.run_turn("yes, send it", source="typed", speak=False)

        self.assertTrue((config.DATA_DIR / "outbox.jsonl").exists())
        replies = [e for e in server.bus.history if e["type"] == "reply"]
        self.assertEqual(replies[-1]["headline"], "Sent to sam@team.example")
        tools_used = [e for e in server.bus.history if e["type"] == "tool"]
        self.assertEqual(tools_used[-1]["name"], "send_email")
        self.assertEqual(tools_used[-1]["args"], {"draft_id": draft["id"]})

    async def test_http_routes_and_unknown_ws_path(self):
        notes.save_note("Check I2S wiring")
        notes_resp = server.process_request(None, self._request("/api/notes"))
        self.assertEqual(notes_resp.status_code, HTTPStatus.OK.value)
        loaded_notes = json.loads(notes_resp.body.decode())
        self.assertEqual(loaded_notes[0]["text"], "Check I2S wiring")

        health_resp = server.process_request(None, self._request("/api/health"))
        self.assertEqual(health_resp.status_code, HTTPStatus.OK.value)
        self.assertEqual(json.loads(health_resp.body.decode())["status"], "Idle")

        index_resp = server.process_request(None, self._request("/"))
        self.assertEqual(index_resp.status_code, HTTPStatus.OK.value)
        self.assertIn(b"<!doctype html>", index_resp.body.lower())

        missing_resp = server.process_request(None, self._request("/api/audio/9999.wav"))
        self.assertEqual(missing_resp.status_code, HTTPStatus.NOT_FOUND.value)

        ws_upgrade = server.process_request(None, self._request("/ui", upgrade="websocket"))
        self.assertIsNone(ws_upgrade)

        bad_ws = FakeWS("/unknown")
        await server.router(bad_ws)
        self.assertTrue(bad_ws.closed)
        self.assertEqual(bad_ws.close_code, 1008)

    async def test_live_websocket_roundtrip_if_loopback_allowed(self):
        try:
            from websockets.asyncio.client import connect
            from websockets.asyncio.server import serve
        except Exception:
            self.skipTest("websockets asyncio client/server unavailable")

        with mock.patch.object(
            server.agent,
            "ask",
            return_value=Reply(headline="Live socket OK", speech="Loopback websocket turn succeeded."),
        ):
            try:
                srv = await serve(
                    server.router,
                    "127.0.0.1",
                    0,
                    max_size=None,
                    process_request=server.process_request,
                )
            except OSError as exc:
                self.skipTest(f"local socket bind not permitted: {exc}")

            async with srv:
                port = srv.sockets[0].getsockname()[1]
                async with connect(f"ws://127.0.0.1:{port}/ui") as client:
                    snap = json.loads(await asyncio.wait_for(client.recv(), timeout=2))
                    self.assertEqual(snap["type"], "snapshot")
                    await client.send(json.dumps({"type": "ask", "text": "ping", "speak": False}))
                    seen_reply = False
                    for _ in range(8):
                        event = json.loads(await asyncio.wait_for(client.recv(), timeout=2))
                        if event.get("type") == "reply":
                            self.assertEqual(event["headline"], "Live socket OK")
                            seen_reply = True
                        if event.get("type") == "status" and event.get("text") == "Idle" and seen_reply:
                            break
                    self.assertTrue(seen_reply)


if __name__ == "__main__":
    unittest.main()
