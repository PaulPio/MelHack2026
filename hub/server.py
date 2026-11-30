"""The hub: one process serving the Charm, the dashboard and its web page.

  ws://<pi>:8765/charm   the ESP32 Charm (protocol in firmware/charm/charm.ino)
  ws://<pi>:8765/ui      dashboards (live events, typed prompts)
  http://<pi>:8765/      the dashboard page (hub/web/)
  http://<pi>:8765/api/notes   notes as JSON
  http://<pi>:8765/api/study   study topics, next review times and minutes per day
  http://<pi>:8765/api/emails  recent Gmail inbox (read-only, once gmail_auth.py has run)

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
from audio import chunks, resample
from events import Bus
from speech import synthesize, transcribe
from tools.gmail import inbox
from tools.notes import search_notes
from tools.study import overview as study_overview

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("hub")

WEB_DIR = config.HUB_DIR / "web"
CHUNK_BYTES = 2048  # 64 ms of 16 kHz 16-bit audio per message
MIN_AUDIO_BYTES = config.CHARM_RATE * 2 // 4  # ignore taps shorter than 0.25 s

bus = Bus()
charms: set = set()
turn_lock = asyncio.Lock()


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


async def speak_on_charms(headline: str, speech: str) -> None:
    bus.emit("lcd", lines=[headline[:16], headline[16:32]])
    if not charms:
        await to_charms(type="say", text=headline)
        return
    bus.emit("status", text="Speaking")
    audio, rate = await asyncio.to_thread(synthesize, speech)
    audio = resample(audio, rate, config.CHARM_RATE)
    await to_charms(type="say", text=headline)
    for ws in list(charms):
        try:
            for part in chunks(audio, CHUNK_BYTES):
                await ws.send(part)
        except Exception:
            charms.discard(ws)
    await to_charms(type="done")


async def fail(text: str) -> None:
    bus.emit("error", text=text)
    bus.emit("status", text="Idle")
    await to_charms(type="error", text=text[:40])


# ---------- One conversation turn ----------

async def run_turn(text: str, source: str, speak: bool) -> None:
    """Heard text -> agent -> reply, shown everywhere and spoken on the Charm if asked."""
    async with turn_lock:
        bus.emit("heard", text=text, source=source)
        await status("Thinking...")
        reply = await asyncio.to_thread(agent.ask, text)
        log.info("reply: %s | %s", reply.headline, reply.speech)
        bus.emit("reply", headline=reply.headline, speech=reply.speech)
        if speak:
            await speak_on_charms(reply.headline, reply.speech)
        else:
            await to_charms(type="say", text=reply.headline)
            await to_charms(type="done")
            bus.emit("lcd", lines=[reply.headline[:16], reply.headline[16:32]])
        bus.emit("status", text="Idle")


async def charm_audio_turn(pcm: bytes, rate: int) -> None:
    if len(pcm) < MIN_AUDIO_BYTES:
        await fail("Too short")
        return
    await status("Hearing you...")
    text = await asyncio.to_thread(transcribe, pcm, rate)
    log.info("heard: %r", text)
    if not text:
        await fail("Didn't catch that")
        return
    await run_turn(text, source="charm", speak=True)


# ---------- WebSocket handlers ----------

async def charm_handler(ws) -> None:
    log.info("Charm connected: %s", ws.remote_address)
    charms.add(ws)
    bus.emit("charm", connected=True)
    pcm = bytearray()
    rate = config.CHARM_RATE
    recording = False
    try:
        async for message in ws:
            if isinstance(message, bytes):
                if recording:
                    pcm.extend(message)
                continue
            msg = json.loads(message)
            if msg.get("type") == "start":
                pcm.clear()
                rate = int(msg.get("rate", config.CHARM_RATE))
                recording = True
                bus.emit("status", text="Listening...")
            elif msg.get("type") == "end" and recording:
                recording = False
                try:
                    await charm_audio_turn(bytes(pcm), rate)
                except Exception as exc:  # keep the Charm alive on any failure
                    log.exception("turn failed")
                    await fail(str(exc))
    finally:
        charms.discard(ws)
        bus.emit("charm", connected=bool(charms))
        log.info("Charm disconnected: %s", ws.remote_address)


async def ui_handler(ws) -> None:
    bus.clients.add(ws)
    try:
        await ws.send(json.dumps(bus.snapshot(), default=str))
        async for message in ws:
            msg = json.loads(message)
            if msg.get("type") == "ask" and str(msg.get("text", "")).strip():
                try:
                    await run_turn(msg["text"].strip(), source="dashboard", speak=bool(msg.get("speak")))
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
    if path == "/api/study":
        return http_response(HTTPStatus.OK, json.dumps(study_overview()).encode(), "application/json")
    if path == "/api/emails":
        return http_response(HTTPStatus.OK, json.dumps(inbox(5)).encode(), "application/json")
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
