"""Mirror the hub's status onto the UNO Q's LCD1602, over USB. No Wi-Fi on the UNO Q needed.

How it connects:
  hub /ui events  ->  this script  ->  adb-forwarded TCP port  ->  arduino-router on the
  UNO Q's Linux side  ->  "lcd" RPC provided by firmware/unoq_lcd on the microcontroller.

Run on the machine that runs the hub, with the UNO Q plugged in over USB-C:
  python lcd_bridge.py
Env: HUB_URL (default ws://localhost:8765/ui), ADB (path to adb), ROUTER_PORT (default 7500).
"""
import asyncio
import json
import logging
import os
import shutil
import socket
import subprocess
from pathlib import Path

import msgpack
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("lcd")

HUB_URL = os.getenv("HUB_URL", "ws://localhost:8765/ui")
ROUTER_PORT = int(os.getenv("ROUTER_PORT", "7500"))
ROUTER_SOCKET = "/var/run/arduino-router.sock"


def find_adb() -> str:
    if os.getenv("ADB"):
        return os.environ["ADB"]
    if shutil.which("adb"):
        return shutil.which("adb")
    # The Arduino UNO Q core ships its own adb.
    for base in (Path.home() / "Library/Arduino15", Path.home() / ".arduino15"):
        hits = sorted(base.glob("packages/arduino/tools/adb/*/adb"))
        if hits:
            return str(hits[-1])
    raise SystemExit("adb not found. Install the arduino:zephyr core or set ADB=/path/to/adb.")


def forward_router() -> None:
    adb = find_adb()
    subprocess.run([adb, "forward", f"tcp:{ROUTER_PORT}", f"localfilesystem:{ROUTER_SOCKET}"],
                   check=True, capture_output=True, timeout=15)
    log.info("UNO Q router forwarded to localhost:%d", ROUTER_PORT)


class Lcd:
    """Minimal msgpack-RPC client for arduino-router: request = [0, msgid, method, params]."""

    def __init__(self):
        self.sock: socket.socket | None = None
        self.msgid = 0
        self.last: tuple[str, str] | None = None

    def _connect(self) -> None:
        forward_router()
        self.sock = socket.create_connection(("127.0.0.1", ROUTER_PORT), timeout=3)

    def show(self, line1: str, line2: str = "") -> None:
        lines = (line1[:16], line2[:16])
        if lines == self.last:
            return
        for attempt in (1, 2):
            try:
                if self.sock is None:
                    self._connect()
                self.msgid += 1
                self.sock.sendall(msgpack.packb([0, self.msgid, "lcd", list(lines)]))
                reply = self._read_reply()
                if reply is not None and reply[2] is not None:
                    log.warning("lcd RPC error: %s", reply[2])
                self.last = lines
                return
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                log.warning("UNO Q not reachable (%s), retry %d", exc, attempt)
                self.close()

    def _read_reply(self):
        unpacker = msgpack.Unpacker(raw=False)
        while True:
            data = self.sock.recv(4096)
            if not data:
                raise OSError("router closed the connection")
            unpacker.feed(data)
            for msg in unpacker:
                if isinstance(msg, list) and len(msg) == 4 and msg[0] == 1 and msg[1] == self.msgid:
                    return msg  # [1, msgid, error, result]

    def close(self) -> None:
        if self.sock:
            self.sock.close()
        self.sock = None


def split(text: str) -> tuple[str, str]:
    text = " ".join(text.split())
    return text[:16], text[16:32]


async def run() -> None:
    lcd = Lcd()
    show = lambda a, b="": asyncio.to_thread(lcd.show, a, b)
    while True:
        try:
            async with connect(HUB_URL) as ws:
                log.info("Connected to hub %s", HUB_URL)
                async for raw in ws:
                    if isinstance(raw, bytes):
                        continue
                    msg = json.loads(raw)
                    kind = msg.get("type")
                    if kind == "snapshot":
                        lines = msg["state"].get("lcd") or ["Ready", ""]
                        await show(*lines[:2])
                    elif kind == "lcd":
                        lines = msg.get("lines") or ["", ""]
                        await show(lines[0], lines[1] if len(lines) > 1 else "")
                    elif kind == "status" and msg.get("text") == "Speaking":
                        pass  # the headline is already on screen while it speaks
                    elif kind == "error":
                        await show(*split("Error: " + str(msg.get("text", ""))))
        except (OSError, ConnectionClosed) as exc:  # hub restarted or not running yet
            log.info("Hub unavailable (%s); retrying", type(exc).__name__)
            await show("Hub offline", "Retrying...")
            await asyncio.sleep(2)


if __name__ == "__main__":
    asyncio.run(run())
