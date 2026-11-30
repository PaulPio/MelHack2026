"""WebSocket server the Charm connects to. See firmware/charm/charm.ino for the protocol.

Run: python server.py
"""
import asyncio
import json
import logging

from websockets.asyncio.server import serve

import config
from agent import Agent
from audio import chunks, resample
from speech import synthesize, transcribe

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("hub")

CHUNK_BYTES = 2048  # 64 ms of 16 kHz 16-bit audio per message
MIN_AUDIO_BYTES = config.CHARM_RATE * 2 // 4  # ignore taps shorter than 0.25 s


async def send(ws, **msg):
    await ws.send(json.dumps(msg))


async def handle_turn(ws, agent: Agent, pcm: bytes, rate: int):
    if len(pcm) < MIN_AUDIO_BYTES:
        await send(ws, type="error", text="Too short")
        return

    await send(ws, type="status", text="Hearing you...")
    text = await asyncio.to_thread(transcribe, pcm, rate)
    log.info("heard: %r", text)
    if not text:
        await send(ws, type="error", text="Didn't catch that")
        return

    await send(ws, type="status", text="Thinking...")
    reply = await asyncio.to_thread(agent.ask, text)
    log.info("reply: %s | %s", reply.headline, reply.speech)

    audio, audio_rate = await asyncio.to_thread(synthesize, reply.speech)
    audio = resample(audio, audio_rate, config.CHARM_RATE)

    await send(ws, type="say", text=reply.headline)
    for part in chunks(audio, CHUNK_BYTES):
        await ws.send(part)
    await send(ws, type="done")


async def charm(ws):
    peer = ws.remote_address
    log.info("Charm connected: %s", peer)
    agent = Agent()
    pcm = bytearray()
    rate = config.CHARM_RATE
    recording = False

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
        elif msg.get("type") == "end" and recording:
            recording = False
            try:
                await handle_turn(ws, agent, bytes(pcm), rate)
            except Exception as exc:  # keep the Charm alive on any failure
                log.exception("turn failed")
                await send(ws, type="error", text=str(exc)[:40])

    log.info("Charm disconnected: %s", peer)


async def main():
    config.require_key()
    async with serve(charm, config.HUB_HOST, config.HUB_PORT, max_size=None):
        log.info("Hub listening on ws://%s:%d/charm", config.HUB_HOST, config.HUB_PORT)
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
