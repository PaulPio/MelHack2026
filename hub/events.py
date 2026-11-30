"""Event bus: everything the hub does is broadcast to connected dashboards.

emit() is safe to call from worker threads (the agent and its tools run in threads).
"""
import asyncio
import json
import time
from collections import deque

# Event types replayed to a dashboard that connects mid-session.
HISTORY_TYPES = {"heard", "reply", "tool", "error"}


class Bus:
    def __init__(self, history: int = 100):
        self.clients: set = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.history: deque = deque(maxlen=history)
        self.state = {"charm_connected": False, "status": "Idle", "lcd": ["Alfred", ""]}

    def attach(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def emit(self, type: str, **data) -> None:
        msg = {"type": type, "ts": time.time(), **data}
        if self.loop is None:
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            self._publish(msg)
        else:
            self.loop.call_soon_threadsafe(self._publish, msg)

    def _publish(self, msg: dict) -> None:
        if msg["type"] in HISTORY_TYPES:
            self.history.append(msg)
        if msg["type"] == "charm":
            self.state["charm_connected"] = msg["connected"]
        elif msg["type"] == "status":
            self.state["status"] = msg["text"]
        elif msg["type"] == "lcd":
            self.state["lcd"] = msg["lines"]
        data = json.dumps(msg, default=str)
        for ws in list(self.clients):
            asyncio.ensure_future(self._send(ws, data))

    async def _send(self, ws, data: str) -> None:
        try:
            await ws.send(data)
        except Exception:
            self.clients.discard(ws)

    def snapshot(self) -> dict:
        return {"type": "snapshot", "state": self.state, "history": list(self.history)}
