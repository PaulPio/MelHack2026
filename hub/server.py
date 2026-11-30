"""The hub: one process serving the Charm, the dashboard and its web page.

  ws://<pi>:8765/charm   the ESP32 Charm (protocol in firmware/charm/charm.ino)
  ws://<pi>:8765/ui      dashboards (live events, typed prompts, computer mic)
  http://<pi>:8765/      the dashboard page (hub/web/)
  http://<pi>:8765/api/notes   notes as JSON
  http://<pi>:8765/api/audio/<id>.wav   recent spoken replies

Runs the same on a Mac: open http://localhost:8765/ and use "Hold to talk"
(browsers only allow the mic on localhost or HTTPS).

Run: python server.py
"""
import asyncio
import json
import logging
import mimetypes
from http import HTTPStatus

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.http11 import Response

import config
from agent import Agent
from audio import chunks, pcm_to_wav, resample
from events import Bus
from speech import synthesize, transcribe
from tools.notes import search_notes
from wake import WakeDetector

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("hub")

WEB_DIR = config.HUB_DIR / "web"
CHUNK_BYTES = 2048  # 64 ms of 16 kHz 16-bit audio per message
MAX_CLIPS = 5  # spoken replies kept for dashboards
MIN_SAMPLE_RATE = 8000
MAX_SAMPLE_RATE = 96000
MAX_RECORDING_SECONDS = 30
MAX_PCM_BYTES = MAX_SAMPLE_RATE * 2 * MAX_RECORDING_SECONDS

bus = Bus()
charms: set = set()
detectors: set[WakeDetector] = set()
turn_lock = asyncio.Lock()
clips: dict[int, bytes] = {}
next_clip_id = 0


def on_tool(name: str, args: dict, result) -> None:
    bus.emit("tool", name=name, args=args, result=result)


agent = Agent(on_tool=on_tool)


# ---------- Talking to the Charm(s) ----------

async def to_charms(**msg) -> None:
    data = json.dumps(msg)
    for ws in list(charms):
        try:
            await ws.send(data)
        except Exception:
            charms.discard(ws)


async def status(text: str) -> None:
    """Show a status on every Charm's LCD and on the dashboards."""
    bus.emit("status", text=text)
    bus.emit("lcd", lines=[text[:16], text[16:32]])
    await to_charms(type="status", text=text)


def store_clip(wav: bytes) -> int:
    """Keep the last few spoken replies so dashboards can play them from /api/audio/<id>.wav."""
    global next_clip_id
    next_clip_id += 1
    clips[next_clip_id] = wav
    for old in [k for k in clips if k <= next_clip_id - MAX_CLIPS]:
        del clips[old]
    return next_clip_id


async def speak_reply(headline: str, speech: str) -> None:
    """Synthesize the reply once, then play it on the Charm and offer it to dashboards."""
    bus.emit("lcd", lines=[headline[:16], headline[16:32]])
    bus.emit("status", text="Speaking")
    audio, rate = await asyncio.to_thread(synthesize, speech)
    bus.emit("audio", id=store_clip(pcm_to_wav(audio, rate)))
    await to_charms(type="say", text=headline)
    if charms:
        pcm16k = resample(audio, rate, config.CHARM_RATE)
        for ws in list(charms):
            try:
                for part in chunks(pcm16k, CHUNK_BYTES):
                    await ws.send(part)
            except Exception:
                charms.discard(ws)
    await to_charms(type="done")


async def fail(text: str) -> None:
    bus.emit("error", text=text)
    bus.emit("status", text="Idle")
    await to_charms(type="error", text=text[:40])


def parse_message(raw: str) -> dict | None:
    try:
        msg = json.loads(raw)
    except Exception:
        return None
    return msg if isinstance(msg, dict) else None


def clean_rate(value) -> int:
    try:
        rate = int(value)
    except (TypeError, ValueError):
        return config.CHARM_RATE
    return max(MIN_SAMPLE_RATE, min(MAX_SAMPLE_RATE, rate))


def append_pcm(buf: bytearray, chunk: bytes, rate: int) -> None:
    limit = min(MAX_PCM_BYTES, rate * 2 * MAX_RECORDING_SECONDS)
    room = limit - len(buf)
    if room > 0:
        buf.extend(chunk[:room])


def set_detectors_busy(active: bool) -> None:
    for detector in list(detectors):
        if active:
            detector.busy()
        else:
            detector.reset()


# ---------- One conversation turn ----------

async def run_turn(text: str, source: str, speak: bool) -> None:
    """Heard text -> agent -> reply, shown everywhere and spoken on the Charm if asked."""
    async with turn_lock:
        set_detectors_busy(True)
        try:
            bus.emit("heard", text=text, source=source)
            await status("Thinking...")
            reply = await asyncio.to_thread(agent.ask, text)
            log.info("reply: %s | %s", reply.headline, reply.speech)
            bus.emit("reply", headline=reply.headline, speech=reply.speech)
            if speak:
                await speak_reply(reply.headline, reply.speech)
            else:
                await to_charms(type="say", text=reply.headline)
                await to_charms(type="done")
                bus.emit("lcd", lines=[reply.headline[:16], reply.headline[16:32]])
            bus.emit("status", text="Idle")
        finally:
            set_detectors_busy(False)


async def voice_turn(pcm: bytes, rate: int, source: str, speak: bool) -> None:
    """Recorded 16-bit mono PCM (from the Charm or a dashboard mic) -> one turn."""
    rate = clean_rate(rate)
    pcm = pcm[: len(pcm) // 2 * 2]
    if len(pcm) < rate * 2 // 4:  # ignore taps shorter than 0.25 s
        await fail("Too short: hold to talk")
        return
    set_detectors_busy(True)
    try:
        await status("Hearing you...")
        text = await asyncio.to_thread(transcribe, pcm, rate)
    finally:
        set_detectors_busy(False)
    log.info("heard (%s): %r", source, text)
    if not text:
        await fail("Didn't catch that")
        return
    await run_turn(text, source=source, speak=speak)


# ---------- WebSocket handlers ----------

async def charm_turn(detector: WakeDetector, text: str) -> None:
    """One voice turn: the hub ignores the mic until the reply has been spoken."""
    detector.busy()
    try:
        await run_turn(text, source="charm", speak=True)
    finally:
        detector.reset()


async def charm_handler(ws) -> None:
    log.info("Charm connected: %s", ws.remote_address)
    charms.add(ws)
    bus.emit("charm", connected=True)
    detector = WakeDetector(
        transcribe=lambda pcm: transcribe(pcm, config.CHARM_RATE),
        threshold=config.WAKE_THRESHOLD,
        end_silence_s=config.END_SILENCE_S,
        rate=config.CHARM_RATE,
    )
    detectors.add(detector)
    pcm = bytearray()
    rate = config.CHARM_RATE
    recording = False
    try:
        async for message in ws:
            if isinstance(message, bytes):
                if recording:
                    append_pcm(pcm, message, rate)
                    continue
                if turn_lock.locked():
                    continue
                # A wake-word client streams audio with no control messages; the
                # Charm sends start/end around its PCM and is handled below.
                events = await asyncio.to_thread(detector.feed, message)
                for event in events:
                    if event["type"] == "wake":
                        bus.emit("wake", phrase=config.WAKE_PHRASE)
                        await status("Listening...")
                    elif event["type"] == "command":
                        try:
                            await charm_turn(detector, event["text"])
                        except Exception as exc:  # keep the Charm alive on any failure
                            log.exception("turn failed")
                            detector.reset()
                            await fail(str(exc))
                continue
            msg = parse_message(message)
            if msg is None:
                continue
            if msg.get("type") == "start":
                pcm.clear()
                rate = clean_rate(msg.get("rate", config.CHARM_RATE))
                recording = True
                detector.reset()
                bus.emit("status", text="Listening...")
            elif msg.get("type") == "end" and recording:
                recording = False
                try:
                    await voice_turn(bytes(pcm), rate, source="charm", speak=True)
                except Exception as exc:  # keep the Charm alive on any failure
                    log.exception("turn failed")
                    await fail(str(exc))
                finally:
                    pcm.clear()
    finally:
        detectors.discard(detector)
        charms.discard(ws)
        bus.emit("charm", connected=bool(charms))
        log.info("Charm disconnected: %s", ws.remote_address)


async def ui_handler(ws) -> None:
    """Dashboards: typed prompts ("ask") and the computer's mic (start, PCM frames, end)."""
    bus.clients.add(ws)
    pcm = bytearray()
    rate = config.CHARM_RATE
    recording = False
    try:
        await ws.send(json.dumps(bus.snapshot(), default=str))
        async for message in ws:
            if isinstance(message, bytes):
                if recording:
                    append_pcm(pcm, message, rate)
                continue
            msg = parse_message(message)
            if msg is None:
                continue
            kind = msg.get("type")
            try:
                if kind == "ask" and str(msg.get("text", "")).strip():
                    # voice=true: the dashboard's "Alfred" wake word heard this command.
                    source = "mic" if msg.get("voice") else "typed"
                    await run_turn(str(msg["text"]).strip(), source=source, speak=bool(msg.get("speak")))
                elif kind == "wake" and not turn_lock.locked():
                    bus.emit("wake", phrase="alfred")
                    await status("Listening...")
                elif kind == "wake_cancel" and not turn_lock.locked():
                    bus.emit("status", text="Idle")
                    bus.emit("lcd", lines=["Ready", 'Say "Alfred"'])
                    await to_charms(type="status", text="Ready")
                elif kind == "start":
                    pcm.clear()
                    rate = clean_rate(msg.get("rate", config.CHARM_RATE))
                    recording = True
                    await status("Listening...")
                elif kind == "end" and recording:
                    recording = False
                    try:
                        await voice_turn(bytes(pcm), rate, source="mic", speak=bool(msg.get("speak")))
                    finally:
                        pcm.clear()
            except Exception as exc:
                log.exception("turn failed")
                await fail(str(exc))
    finally:
        bus.clients.discard(ws)


async def router(ws) -> None:
    path = ws.request.path.split("?")[0]
    if path == "/charm":
        await charm_handler(ws)
    elif path == "/ui":
        await ui_handler(ws)
    else:
        await ws.close(code=1008, reason="unknown path")


# ---------- Plain HTTP: dashboard page and JSON ----------

def http_response(status: HTTPStatus, body: bytes, content_type: str) -> Response:
    headers = Headers([
        ("Content-Type", content_type),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
    ])
    return Response(status.value, status.phrase, headers, body)


def process_request(connection, request):
    path = request.path.split("?")[0]
    if request.headers.get("Upgrade", "").lower() == "websocket":
        return None  # let the WebSocket handshake continue
    if path == "/api/notes":
        body = json.dumps(search_notes("", limit=50)).encode()
        return http_response(HTTPStatus.OK, body, "application/json")
    if path.startswith("/api/audio/") and path.endswith(".wav"):
        clip = path[len("/api/audio/") : -len(".wav")]
        wav = clips.get(int(clip)) if clip.isdigit() else None
        if wav is None:
            return http_response(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")
        return http_response(HTTPStatus.OK, wav, "audio/wav")
    if path == "/api/health":
        return http_response(HTTPStatus.OK, json.dumps(bus.state).encode(), "application/json")
    name = "index.html" if path == "/" else path.lstrip("/")
    file = (WEB_DIR / name).resolve()
    if file.is_file() and WEB_DIR.resolve() in file.parents:
        ctype = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        return http_response(HTTPStatus.OK, file.read_bytes(), ctype)
    return http_response(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")


async def main() -> None:
    config.require_key()
    bus.attach(asyncio.get_running_loop())
    async with serve(router, config.HUB_HOST, config.HUB_PORT, max_size=None, process_request=process_request):
        log.info("Hub on ws://%s:%d/charm  dashboard http://localhost:%d/", config.HUB_HOST, config.HUB_PORT, config.HUB_PORT)
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
