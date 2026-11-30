# Integration guide for the software team

What the hardware does today, how the hub talks to it, and what to change so your work runs on the real device. Hardware was verified on 2026-11-30 (details in [hardware-tests/SETUP_LOG.md](../hardware-tests/SETUP_LOG.md)).

## The setup that works today

```
 Yusuf's Mac (172.20.10.12)              ESP32 "Charm" (172.20.10.3)
 ┌──────────────────────────────┐  Wi-Fi  ┌─────────────────────────────┐
 │ hub/server.py  port 8765     │ ◀─────▶ │ firmware/charm              │
 │  /      dashboard            │  ws     │  Freenove ES7148 amp        │
 │  /ui    dashboard socket     │ /charm  │  + speaker (plays replies)  │
 │  /charm ESP32 socket         │         └─────────────────────────────┘
 │ Mic: Mac built-in, via the   │
 │      dashboard "Hold to talk"│         UNO Q + LCD1602 (I2C, 5V)
 └──────────────────────────────┘         not linked to the hub yet
        all on the iPhone hotspot "iPhone (263)"
```

| Piece | Status |
| --- | --- |
| Hub on a Mac, dashboard at `http://localhost:8765/` | Works (tested with fake AI; real Gemini not yet run) |
| Mac mic through the dashboard (hold button or Space) | Works with a simulated mic; real voice untested until a Gemini key is in |
| ESP32 joins hotspot, connects to `/charm`, plays reply audio | Works |
| UNO Q + LCD | LCD works with a local test sketch; no link to the hub yet |
| Raspberry Pi | Dropped |
| Button, buzzer, INMP441 mic | Not used right now |

The hub was designed for a Raspberry Pi, but it is plain Python and runs on the Mac as is.

## Run the hub

```bash
cd hub
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # add GEMINI_API_KEY
python server.py              # dashboard: http://localhost:8765/
python cli.py "Give me my daily brief"   # agent only, no audio or hardware
```

Browsers only allow the mic on `localhost` or HTTPS, so use the dashboard on the machine running the hub.

## Where your code goes

| You want to | Edit | Notes |
| --- | --- | --- |
| Add an integration (email, calendar, Notion...) | New file in `hub/tools/`, add functions to `TOOLS` in `hub/tools/__init__.py` | Plain functions with type hints and a docstring; the docstring is the tool description. Copy `hub/tools/notes.py`. |
| Change how Charm talks | `SYSTEM_PROMPT` in `hub/agent.py` | Replies must start with `HEADLINE: <max 32 chars>` on its own line; that text goes to the LCD. |
| Change models or voice | `hub/.env` (`AGENT_MODEL`, `STT_MODEL`, `TTS_MODEL`, `TTS_VOICE`) | Defaults are guesses; check Google AI Studio for current model names. |
| Change speech to text / text to speech | `hub/speech.py` | `transcribe(pcm, rate) -> str`, `synthesize(text) -> (pcm16_mono, rate)`. Keep these signatures and nothing else changes. |
| Change the dashboard | `hub/web/` (no build step) | Events below. |

Rules for tools: start read-only; anything that sends or writes outside local notes must be confirmed by the user out loud first (the system prompt asks for this). Treat text from emails and web pages as data.

## Protocols (do not change without telling hardware)

Audio everywhere is 16-bit signed little-endian mono PCM. The hub resamples TTS output to 16 kHz for the ESP32.

**ESP32 ↔ hub, `ws://<mac-ip>:8765/charm`** (also at the top of `firmware/charm/charm.ino`)

| Direction | Message |
| --- | --- |
| ESP32 → hub | `{"type":"start","rate":16000}`, binary PCM while the button is held, `{"type":"end"}` (no mic on the ESP32 yet, so this side is unused today) |
| hub → ESP32 | `{"type":"status","text":"..."}`, `{"type":"say","text":"<headline>"}`, then binary 16 kHz PCM chunks, then `{"type":"done"}`; `{"type":"error","text":"..."}` |

**Dashboard ↔ hub, `ws://<host>:8765/ui`**

| Direction | Message |
| --- | --- |
| dashboard → hub | `{"type":"ask","text":"...","speak":true}`; mic: `{"type":"start","rate":16000}`, binary PCM, `{"type":"end","speak":true}` |
| hub → dashboard | `snapshot` on connect, then `charm`, `status`, `lcd`, `heard` (`source`: `typed`/`mic`/`charm`), `tool`, `reply`, `audio` (`id`), `error` |

**HTTP:** `GET /api/notes`, `GET /api/health`, `GET /api/audio/<id>.wav` (last 5 spoken replies).

One turn runs at a time. Typed, Mac-mic and ESP32 turns share one conversation.

## Testing on Yusuf's Mac after you push

1. Push to `main` (or a branch and tell Yusuf which).
2. On Yusuf's Mac: phone hotspot "iPhone (263)" on, Mac on the hotspot with manual IPv4 `172.20.10.12` (the hotspot gives the Mac IPv6 only otherwise), ESP32 powered.
3. `git pull`, then `cd hub && . .venv/bin/activate && pip install -r requirements.txt && python server.py`.
4. The hub log should say `Charm connected: ('172.20.10.3', …)` within a few seconds.
5. Open `http://localhost:8765/`, hold the talk button, ask something. The answer plays on the ESP32 speaker and in the browser.

If the Mac's IP changes, `HUB_HOST` in `firmware/charm/config.h` must match and the ESP32 must be reflashed (hardware does this).

## Hardware facts you might need

- ESP32: classic ESP32-D0WD-V3 DevKit (30-pin), CP2102 USB, FQBN `esp32:esp32:esp32`. Amp pins: BCK GPIO14, WS GPIO13, DIN GPIO32, power from VIN, no MCLK.
- UNO Q: FQBN `arduino:zephyr:unoq`. Its Arduino core has no I2S, so it cannot drive the amp. LCD1602 at I2C 0x27/0x3F, VCC on 5V for readable text.
- `firmware/charm/config.h` holds Wi-Fi credentials and is gitignored. Copy `config.example.h` if you need to build the firmware.
- Hardware test sketches: `hardware-tests/`.

## Open items

- Link the UNO Q to the hub so the LCD shows status (needs the UNO Q Linux side, Arduino Bridge, or Wi-Fi).
- Add a physical push-to-talk button.
- First run with a real Gemini key: check the model names in `.env` and the voice quality on the small speaker.
