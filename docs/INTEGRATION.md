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
| Hub on a Mac, dashboard at `http://localhost:8765/` | Works (tested with fake AI and live Gemini + demo/Gmail/Notion tools) |
| Mac mic through the dashboard (hold button or Space) | Works with simulated and real mic input |
| ESP32 joins hotspot, connects to `/charm`, plays reply audio | Works |
| UNO Q + LCD | LCD works with a local test sketch; no link to the hub yet |
| Raspberry Pi | Dropped |
| Button, buzzer, INMP441 mic | Supported in `firmware/charm/charm.ino`; not wired on the speaker-only breadboard rig today (`CONTINUOUS_MIC` defaults to `0`) |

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

Rules for tools: start read-only; anything that sends or writes outside local notes must be confirmed by the user out loud first (the system prompt and confirmation gate enforce this). Treat text from emails and web pages as data.

## Protocols (do not change without telling hardware)

Audio everywhere is 16-bit signed little-endian mono PCM at 16,000 Hz (`CHARM_RATE = 16000`). The hub resamples TTS output to 16 kHz and streams 2048-byte (64 ms) binary WebSocket frames to `/charm`.

**ESP32 ↔ hub, `ws://<mac-ip>:8765/charm`** (also at the top of `firmware/charm/charm.ino`)

| Direction | Message |
| --- | --- |
| ESP32 → hub (continuous wake-word mode, `CONTINUOUS_MIC=1`) | Continuous binary 16 kHz, 16-bit signed mono PCM frames (512 samples / 1024 bytes / 32 ms per chunk) with no `start`/`end` control messages. The hub's `WakeDetector` (`hub/wake.py`) runs an RMS energy gate (`WAKE_THRESHOLD`), waits for `END_SILENCE_S` of trailing silence, transcribes the utterance, and wakes on `"Hey Mel"`. |
| ESP32 → hub (legacy push-to-talk mode, always active on `PIN_BUTTON` GPIO27) | `{"type":"start","rate":16000}`, then binary 16 kHz, 16-bit signed mono PCM frames while the button is held, then `{"type":"end"}` on release. When `CONTINUOUS_MIC=0` (default in `config.example.h`), no mic audio is streamed unless the button is held, avoiding floating-pin noise when the INMP441 mic is unplugged. |
| hub → ESP32 | `{"type":"status","text":"..."}` (show on LCD), `{"type":"say","text":"<headline>"}` (show headline and mute mic), followed by binary 16 kHz, 16-bit signed mono PCM chunks, then `{"type":"done"}` (resume mic after playback queue and I2S DMA tail drain); `{"type":"error","text":"..."}` (clear playback queue, show error, beep 3×). |

### Firmware playback & capture safety guarantees

- **Pin map preserved (`tools/pincheck.py`):**
  - `PIN_BUTTON` = GPIO27 (`INPUT_PULLUP`)
  - `PIN_I2S_BCK` = GPIO14 (shared mic SCK + amp BCLK)
  - `PIN_I2S_WS` = GPIO13 (shared mic WS + amp LRC)
  - `PIN_MIC_SD` = GPIO33 (INMP441 SD)
  - `PIN_AMP_DIN` = GPIO32 (Freenove ES7148 / MAX98357A DIN)
  - `PIN_SDA` = GPIO21, `PIN_SCL` = GPIO22 (LCD1602 I2C at `LCD_ADDR`, default `0x27`)
  - `PIN_BUZZER` = GPIO19 (active LOW at boot)
- **Playback mic mute & DMA drain:** Mic capture/streaming is muted immediately on `{"type":"say"}` or the first incoming binary PCM frame. It stays muted until `{"type":"done"}` is received, the 16,384-sample (1.024 s) playback ring buffer drains through `servicePlayback()`, and a `140 ms` post-playback settle tail (`PLAYBACK_TAIL_MS`, covering the 6×240-frame I2S TX DMA tail plus room echo) elapses. Before mic capture resumes, `drainMicDma()` flushes stale I2S RX DMA frames and `flushI2sSilence()` zeroes the TX buffer. A `PLAYBACK_STALE_MS` (8 s) watchdog unmutes automatically if `done` is ever dropped.
- **Non-blocking WebSocket servicing:** Incoming binary PCM chunks are queued in `playQueue` and fed to `i2s.write()` in 256-frame (16 ms) batches inside `loop()` alongside `ws.loop()`, preventing WebSocket heartbeat timeouts during multi-second spoken replies.
- **Headless I2C safety:** `setup()` probes `LCD_ADDR` on I2C before driving `LiquidCrystal_I2C`; if the LCD is on the UNO Q instead of the ESP32 I2C bus, the sketch logs LCD lines to `Serial` without stalling I2C.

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

## Hardware facts & current limitations

- **ESP32:** classic ESP32-D0WD-V3 DevKit (30-pin), CP2102 USB, FQBN `esp32:esp32:esp32`. Amp pins: BCK GPIO14, WS GPIO13, DIN GPIO32, power from VIN, no MCLK.
- **UNO Q:** FQBN `arduino:zephyr:unoq`. Its Arduino core has no I2S, so it cannot drive the amp. LCD1602 at I2C 0x27/0x3F, VCC on 5V for readable text.
- **Configuration:** `firmware/charm/config.h` holds Wi-Fi credentials and is gitignored. `firmware/charm/charm.ino` falls back to `config.example.h` via `__has_include("config.h")` so CI and local compile checks succeed without a private `config.h`.
- **Enable continuous wake-word streaming on ESP32:** Once the INMP441 microphone is wired to GPIO14 (SCK), GPIO13 (WS), GPIO33 (SD), 3V3, and GND (L/R tied to GND), define `#define CONTINUOUS_MIC 1` in `firmware/charm/config.h`. Leave `CONTINUOUS_MIC 0` when the mic pin is unwired so floating I2S data does not trigger hub wake checks.
- **Local verification status:**
  - `python tools/pincheck.py` verified all 8 classic ESP32 DevKit GPIOs (27, 14, 13, 33, 32, 21, 22, 19) against strapping/flash/PSRAM/input-only rules and confirmed exact agreement with `firmware/charm/config.example.h` (`problems: 0`).
  - `arduino-cli` (`C:\Users\paulr\AppData\Local\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe`, core `esp32:esp32` 3.3.12) was checked locally; full offline compilation of `firmware/charm/charm.ino` requires the third-party `WebSockets` (Markus Sattler) and `LiquidCrystal I2C` (Frank de Brabander) libraries to be installed in the local Arduino sketchbook (`~/Documents/Arduino/libraries`), which are installed on Yusuf's Mac (`hardware-tests/SETUP_LOG.md`) but not preinstalled on this Windows machine.
- Hardware test sketches: `hardware-tests/`.

## Open items

- Link the UNO Q to the hub so the LCD shows status (needs the UNO Q Linux side, Arduino Bridge, or Wi-Fi).
- Wire the physical push-to-talk button (GPIO27) and INMP441 mic (GPIO33) on the breadboard, then set `CONTINUOUS_MIC 1` in `config.h` for hands-free `"Hey Mel"`.
- First run with a real Gemini key on the speaker rig: check the model names in `.env` and tune `SPEAKER_ATTEN_SHIFT` / `WAKE_THRESHOLD` for the room.
