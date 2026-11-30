# Agent handoff: firmware/dashboard integration

Updated: 2026-11-30. Repository: https://github.com/PaulPio/MelHack2026

## Start here

Work on `integration/firmware-dashboard`, not `main`. Integration commit `77d3538` was pushed and its remote SHA confirmed. The working tree was clean before this handoff was added. This document is a separate documentation-only commit after that integration commit.

The next priority is a successful firmware build followed by a physical-device smoke test. Do not treat passing mocked software tests as proof of physical hardware or live cloud readiness.

## Architecture and current target

- `hub/server.py`: Python HTTP/WebSocket hub on port 8765; shared conversation, one turn at a time.
- `hub/agent.py`, `hub/speech.py`, `hub/wake.py`: agent/tool loop, Gemini speech, and hub-side wake detection.
- `hub/tools/`: notes, daily brief, Gmail/demo email, Notion/demo workspace, and send-confirmation logic.
- `hub/web/`: Alfred dashboard, plain HTML/CSS/JavaScript with no build step. Supports typed requests, browser microphone capture, reply playback, tool events, notes, connection status, and an LCD preview.
- `firmware/charm/`: classic ESP32 Arduino firmware. Receives spoken replies and supports optional microphone/button input.
- `tools/pincheck.py`: validates default ESP32 pin assignments.

The intended current rig is a laptop/Mac running the hub and browser microphone, plus an ESP32 and speaker on the same hotspot. The Raspberry Pi described in older README sections is not required. The separate UNO Q LCD has no hub link yet; an LCD preview on the dashboard is not proof that the physical LCD is integrated.

## Completed integration

The integration branch combines existing wake-word, Gmail, Notion, and email-confirmation work with firmware/hub updates and an adapted dashboard design from `origin/Cris_g`. The dashboard uses supported notes/email/Notion tools instead of inventing missing study or Gmail-specific HTTP endpoints. Do not infer that all of `origin/Cris_g` was merged from the imported design alone.

Firmware adds a playback queue, microphone mute during replies, post-playback DMA draining, optional continuous capture, and headless LCD probing. Continuous capture defaults off for the speaker-only rig. These firmware behaviors still require compilation and hardware validation.

## Contracts to preserve

Audio is signed little-endian PCM16 mono. Device audio is 16 kHz.

- Device socket: `ws://<hub-ip>:8765/charm`. Push-to-talk sends `{"type":"start","rate":16000}`, binary PCM, then `{"type":"end"}`. Continuous wake mode sends binary PCM without start/end messages.
- Hub to device: `status` and `say` text messages with a `text` field; binary reply PCM follows `say`; `done` ends the reply. `error` includes text. Preserve microphone suppression through playback completion.
- Dashboard socket: `/ui`. Typed requests use `{"type":"ask","text":"...","speak":true}`. Browser microphone uses start/rate, binary PCM, then `{"type":"end","speak":true}`.
- Dashboard events: `snapshot`, `charm`, `status`, `lcd`, `heard`, `tool`, `reply`, `audio`, `error`. An `audio` event carries an `id` for the WAV endpoint.
- HTTP: `/`, `/api/health`, `/api/notes`, `/api/audio/<id>.wav` (last five clips), and dashboard static assets.

Preserve explicit email-send confirmation and treat email/page content as untrusted data. Do not send real email as a routine test.

## Setup

On the test machine, fetch and switch to `integration/firmware-dashboard`, then pull fast-forward only. Preserve any existing local work first.

Hub setup on macOS/Linux:

```bash
cd hub
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Fill in local configuration, then:
python server.py
```

Do not overwrite an existing `.env`. On Windows, use the virtual environment's `Scripts` directory instead of `bin`. Open `http://localhost:8765/` on the hub machine for browser microphone access; non-local HTTP pages do not generally get microphone permission.

`hub/.env.example` documents Gemini, model/voice, bind address, wake threshold, and Notion configuration. Gmail authorization uses the local token described in `docs/AI.md`; without credentials, email and Notion have demo fallbacks. A plausible demo result is not proof of a live service connection. Never commit `.env`, OAuth tokens, client secrets, or private firmware configuration.

For ESP32, copy `firmware/charm/config.example.h` to private `config.h`, set Wi-Fi and the actual hub LAN IP, and use ESP32 core 3.x with FQBN `esp32:esp32:esp32`. Install WebSockets by Markus Sattler and LiquidCrystal I2C by Frank de Brabander. The example configuration is a compile fallback only; its placeholder network values will not connect.

Pin map: button 27, I2S BCLK 14, WS 13, microphone data 33, speaker data 32, I2C SDA 21/SCL 22, buzzer 19. Verify against the physical board before flashing. Leave `CONTINUOUS_MIC=0` without a fitted microphone; enable it only after wiring and validating the INMP441.

## Verification actually observed

Immediately before integration commit `77d3538`, the following checks passed:

```text
python -m unittest discover -s hub/tests -v
Ran 52 tests — OK

python tools/pincheck.py
problems: 0
```

Tests include JavaScript syntax, mocked headless-browser behavior, route/assets checks, wake detection, email confirmation, demo/mocked Notion behavior, device continuous and legacy microphone flows, browser microphone/audio routes, malformed input, playback wake suppression, and a real loopback WebSocket round trip with mocked cloud behavior. Test names containing "Live" do not establish access to real external services.

Git push succeeded, and `git ls-remote` confirmed integration SHA `77d3538d0748b5076b5b240882a9c38222ec30ca` on the remote branch. No merge into `main` was performed.

## Limitations and documentation caveats

- No successful build of the integrated firmware was observed. `arduino-cli` was not on PATH when compilation was attempted. `docs/INTEGRATION.md` records a bundled Arduino IDE CLI path and missing third-party libraries; check that executable and its help before using it rather than assuming Arduino tooling is absent.
- Private `firmware/charm/config.h` was absent on this Windows checkout when checked. The hardware-test machine may have its own configuration.
- The current integrated firmware was not flashed or physically tested during this integration session. Speaker playback, reconnect behavior, microphone levels, and echo recovery remain unverified here.
- Live Gemini speech/model availability, Gmail authorization, Notion permissions, and quotas were not established by these regression tests.
- `README.md` contains historical contradictions: Pi-based setup, button versus voice-only language, and an old starter-code status. `docs/INTEGRATION.md` also includes historical/live-test claims that were not independently confirmed in this session. Use this handoff's evidence boundary when reporting readiness.
- The UNO Q LCD link is unfinished. Device microphone/button wiring is optional for the initial browser-microphone-to-speaker test, but required for those input modes.
- Earlier conversational claims about future Google Workspace MCP policy were not verified during this handoff. Do not treat them as authoritative requirements; consult current official documentation if that work is resumed. MCP migration is outside this integration.

## Next priorities

1. Build the integrated firmware using the actual Arduino toolchain and required libraries; record the exact output and board/core versions.
2. Configure and flash the test ESP32 with the correct network/hub address. Start the hub, observe `/api/health` and the actual `/charm` connection, then test browser microphone to speaker using safe prompts.
3. Verify repeated replies and network reconnects. If microphone hardware is present, test push-to-talk and continuous wake separately, especially microphone recovery after playback.
4. Validate live cloud services explicitly with authorized accounts and read-only operations first. Any real send/write needs appropriate user approval.
5. Integrate the separate UNO Q LCD only if required for the demo; it is separate unfinished work, not a completed part of the speaker test path.

Keep the software regression suite passing, preserve unrelated teammate changes, and distinguish observed results from expected behavior in the next handoff.
