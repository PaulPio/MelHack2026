# Pocket AI Charm

A push-to-talk voice device. Hold the button, say what you want, let go. A Raspberry Pi hub turns your voice into text, runs an agent that calls tools (notes, daily brief, and whatever the team adds), and speaks the answer back through the Charm's speaker. The LCD shows what is happening.

Built at MelHack 2026 with [Mel](https://www.openmel.dev/), the agentic terminal, as our build environment.

> **Current setup (2026-11-30): no Raspberry Pi.** The hub runs on a Mac, the Mac's built-in mic is used through the dashboard, a classic ESP32 plays replies through the Freenove ES7148 amp and speaker, and an Arduino UNO Q drives the LCD. Everything joins a phone hotspot. **Software team: start with [docs/INTEGRATION.md](docs/INTEGRATION.md).** The sections below describe the original Pi-based design; the hub code is the same.

## How it works

```
 Charm (ESP32)                     Hub (Raspberry Pi 3)                  Cloud
 ┌───────────────┐  ws /charm     ┌───────────────────────────┐        ┌──────────────┐
 │ button, mic   │ ─ audio in ──▶ │ server.py                 │ ─────▶ │ Gemini:      │
 │ speaker, LCD  │ ◀─ audio out ─ │  speech.py  (STT / TTS)   │ ◀───── │ speech + LLM │
 │ buzzer        │ ◀─ status ──── │  agent.py   (tool loop)   │        └──────────────┘
 └───────────────┘                │  tools/     (integrations)│
                                  │  events.py  (event bus)   │
 Dashboard (browser)  ws /ui      │  web/       (dashboard)   │
 ┌───────────────┐ ◀─ events ──── │                           │
 │ live feed,    │ ── typed ────▶ │                           │
 │ notes, LCD    │    prompts     └───────────────────────────┘
 └───────────────┘
```

1. Say "Hey Mel": the Charm streams 16 kHz mic audio to the hub, which wakes on the phrase.
2. Pause: the hub notices the silence, transcribes the question, and the agent calls tools.
3. The hub turns the answer into speech and streams it back. The LCD shows a short headline.
4. Every step is broadcast to the dashboard at `http://<pi-ip>:8765/`.

API keys live only on the hub, never in the ESP32 firmware.

The device is voice-only: there is no button. Wake word, email and Notion tools, and the
confirmation rule are in [docs/AI.md](docs/AI.md).

## Backend and frontend

**Backend** (`hub/`, Python): one process on port 8765.

| Path | What |
| --- | --- |
| `ws /charm` | The ESP32. Protocol is documented at the top of `firmware/charm/charm.ino`. |
| `ws /ui` | Dashboards. The hub sends `snapshot` on connect, then `charm`, `status`, `lcd`, `heard`, `tool`, `reply`, `error` events. A dashboard sends `{"type":"ask","text":"...","speak":true}`. |
| `GET /` | The dashboard (`hub/web/`). |
| `GET /api/notes` | Notes as JSON. |
| `GET /api/health` | Hub state as JSON. |

Turns are handled one at a time, and the Charm and dashboard share one conversation, so a follow-up typed on the dashboard continues what was said aloud.

**Frontend** (`hub/web/`, plain HTML/CSS/JS, no build step): shows hub and Charm connection, a copy of the LCD, the live conversation with every tool call, and notes. The text box and demo buttons send prompts and can make the Charm speak the answer. It doubles as the backup if voice fails on stage.

## Hardware

| Part | Role |
| --- | --- |
| Raspberry Pi 3 | Hub: runs `hub/` |
| ESP32 DevKit (classic) | The Charm: runs `firmware/charm/` |
| INMP441 I2S MEMS mic | Voice in |
| I2S amplifier (kit audio module or MAX98357A) + speaker | Voice out |
| LCD1602 with I2C backpack | Status text |
| Push button, active buzzer, breadboard, jumpers | Input and error beeps |
| Phone hotspot or travel router | Our own network for the Charm and the Pi |

No 3D-printed shell: the Charm lives on a breadboard.

### Charm pin map (classic ESP32 DevKit)

| Signal | GPIO | Connects to |
| --- | --- | --- |
| Button | 27 | Other leg to GND (internal pull-up) |
| I2S bit clock | 14 | Mic SCK and amp BCLK |
| I2S word select | 13 | Mic WS and amp LRC |
| Mic data | 33 | INMP441 SD |
| Speaker data | 32 | Amp DIN |
| I2C SDA | 21 | LCD SDA |
| I2C SCL | 22 | LCD SCL |
| Buzzer | 19 | Active buzzer + |

- Mic: power from **3V3**, tie L/R to GND.
- LCD: power from **5V**. Address is usually `0x27` or `0x3F`. If text is blank, turn the contrast knob.
- If your ESP32 is an S3 or C3, the pins change: update `firmware/charm/config.h` and run `python3 -I tools/pincheck.py`.

**Step-by-step build and test guide: [docs/HARDWARE.md](docs/HARDWARE.md).** Full wiring diagram: [docs/diagrams/charm-wiring.png](docs/diagrams/charm-wiring.png). Original plan: [docs/PLAN.md](docs/PLAN.md).

## Setup

### 1. Hub (Raspberry Pi 3)

Flash Raspberry Pi OS Lite (64-bit) with Raspberry Pi Imager. In its settings turn on SSH and set the Wi-Fi to your hotspot. Then on the Pi:

```bash
git clone https://github.com/PaulPio/MelHack2026.git
cd MelHack2026/hub
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # then put your GEMINI_API_KEY in .env
python server.py
```

Get a free Gemini key at Google AI Studio. Note the Pi's IP address (`hostname -I`); the Charm needs it. Open `http://<pi-ip>:8765/` on any laptop or phone on the same network for the dashboard.

You can test the agent with no hardware, on the Pi or on a Mac:

```bash
python cli.py "Save a note: call the printer on Monday"
python cli.py "Give me my daily brief"
python cli.py --speak "What time is it?"   # also writes reply.wav
```

### 2. Charm (ESP32)

In the Arduino IDE (or arduino-cli):

1. Install the **esp32** board package by Espressif (version 3.x).
2. Install libraries: **WebSockets** by Markus Sattler, **LiquidCrystal I2C** by Frank de Brabander.
3. Copy `firmware/charm/config.example.h` to `firmware/charm/config.h` and fill in Wi-Fi and the Pi's IP.
4. Board: *ESP32 Dev Module*. Upload `firmware/charm/charm.ino`.
5. Open the serial monitor at 115200 baud. The LCD should say `Ready`.

Test one part at a time: LCD, button, buzzer, then mic, then speaker.

## Adding an integration

Each integration is a Python file in `hub/tools/` with plain functions that have type hints and a docstring. The agent sees the docstring as the tool description.

1. Copy `hub/tools/notes.py` to `hub/tools/<name>.py` and write your functions.
2. Add them to `TOOLS` in `hub/tools/__init__.py`.
3. Test with `python cli.py "<something that should use it>"`.

Rules: start read-only, and make anything that sends or writes ask for spoken confirmation first. Use test accounts on stage.

## Team

| Who | Area |
| --- | --- |
| Hardware pair | Charm wiring, firmware, LCD states, audio tuning |
| Software pair | Hub, agent prompt, integrations |

## Repo layout

```
firmware/charm/   ESP32 sketch (Arduino)
hub/              Raspberry Pi hub: WebSocket server, speech, agent, event bus
hub/tools/        Integrations the agent can call
hub/web/          Dashboard frontend
docs/             Hardware guide, original plan, wiring diagrams
tools/pincheck.py Checks the ESP32 pin map for conflicts
```

## Status

Starter code. Not yet tested on real hardware. Gemini model names are set in `hub/.env` and may need updating.
