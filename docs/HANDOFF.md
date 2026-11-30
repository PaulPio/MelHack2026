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

## Hardware verification on Yusuf's Mac (2026-11-30, after `16a1046`)

Observed on the hardware machine with the integration branch at `16a1046`:

- Tooling: macOS 15.6 (Apple Silicon), `arduino-cli` 1.6.0, ESP32 core `esp32:esp32` 3.3.12, WebSockets 2.7.2, LiquidCrystal I2C 1.1.2.
- Build: `arduino-cli compile -b esp32:esp32:esp32 firmware/charm` succeeded, 1,128,167 bytes (86% of flash). Private `config.h` from the earlier rig was used; it has no `CONTINUOUS_MIC` or `SPEAKER_ATTEN_SHIFT`, so the firmware defaults applied (continuous mic off, no attenuation).
- Flash: uploaded to the classic ESP32 (ESP32-D0WD-V3, CP2102). It joined the hotspot as 172.20.10.3 and connected to `/charm` on the Mac at 172.20.10.12.
- Playback: typed requests from `/ui` with `speak: true` were streamed to the device and heard on the Freenove ES7148 amp and speaker. Four turns in a row all produced audio (about 0.6 s each), with no device disconnects.
- Reconnect: after the hub process was stopped and restarted, the device reconnected in about 3 s and played the next reply.
- Hub tests: all 52 pass with 1 skipped, run as `cd hub/tests && python -m unittest test_brief test_email_confirm test_frontend test_notion test_protocol test_wake`. `python -m unittest discover -s hub/tests` from the repo root fails on this machine because `hub/tests` is not a package.

Not covered by these runs: the hub used stubbed `transcribe`, `synthesize` and `Agent.ask` (no `hub/.env` with a Gemini key on this machine), so replies were a test tone, not speech. Device microphone, button and continuous wake mode were not tested, because no mic or button is wired to the ESP32. The UNO Q LCD is still not linked.

Rig specifics: the ESP32 is a 30-pin DevKit, so GPIO0 (MCLK) is not broken out; the ES7148 works without MCLK. The amp is powered from VIN. The iPhone hotspot gives the Mac IPv6 only by default, so the Mac uses manual IPv4 172.20.10.12 / 255.255.255.240, router 172.20.10.1.

## Live Gemini run on Yusuf's Mac (2026-11-30)

- The real hub ran with a real Gemini key: a typed request was answered by the agent and spoken on the ESP32 speaker (heard). On a pre-recorded phrase, speech to text and a `daily_brief` agent turn returned correct results (about 3 s STT, 2 s agent).
- Models used: `AGENT_MODEL=gemini-3.5-flash-lite` and `STT_MODEL=gemini-3.5-flash-lite`, set as environment overrides at launch. `gemini-3.8-flash` is listed for the key but was not exercised live.
- The key lists **no Gemini TTS model**; `gemini-2.5-flash-preview-tts` returns not found. `hub/speech.py` now falls back to the macOS `say` voice (16 kHz WAV, about 1.3 s per reply) when Gemini TTS fails and the hub runs on a Mac. `TTS_ENGINE=macos` skips the Gemini attempt.
- Do not use `gemini-omni-flash-preview` for speech: through the Interactions API it returned an MP4 video after about 30 s, and two such calls pushed the project into its monthly spend-cap rate limit (HTTP 429). The cheaper `flash-lite` model still worked afterwards.
- Not yet observed: a turn spoken by a person into the dashboard microphone.

## "Alfred" wake word and the UNO Q status LCD (2026-11-30)

- **Wake word (dashboard):** the "Start listening for "Alfred"" button uses the browser's SpeechRecognition (Chrome or Safari, on `localhost`). Saying "Alfred, …" sends only the words after the name as `{"type":"ask","voice":true}`. A bare "Alfred" waits up to 8 s for the next sentence. Speech without the name is ignored, so no Gemini call is made per utterance. Listening pauses during a turn and while the reply plays. New `/ui` messages: `wake` (hub shows "Listening...") and `wake_cancel` (back to Ready). Verified in a browser with injected transcripts against the real hub; a live spoken test in Chrome is pending. Separate from Paul's hub-side "Hey Mel" detector, which still serves `/charm` continuous audio.
- **UNO Q LCD:** `firmware/unoq_lcd` provides an `lcd(line1, line2)` RPC through Arduino_RouterBridge 0.4.4. `hub/lcd_bridge.py` runs next to the hub. It mirrors `/ui` `lcd`/`error` events to that RPC through `adb forward tcp:7500 localfilesystem:/var/run/arduino-router.sock`, over the UNO Q's USB-C cable, with no Wi-Fi on the UNO Q. Requires `msgpack` (added to requirements) and the adb bundled with the `arduino:zephyr` core. The RPC calls were accepted on the hardware; the bridge reconnects after hub restarts.
- Run order on the hub machine: `python server.py`, then `python lcd_bridge.py`, then open `http://localhost:8765/` in Chrome.

## Web search tool (2026-11-30)

- `hub/tools/web.py` adds `web_search(question)`. It makes a separate Gemini call with only the `google_search` tool (Google Search grounding), so it does not depend on a model allowing built-in search alongside function tools. It returns `untrusted_web_result`, source titles and the queries used. `SEARCH_MODEL` in `.env` overrides the model (empty = `AGENT_MODEL`).
- The system prompt tells the agent to search for current or uncertain facts and name the main source.
- Observed with `gemini-3.5-flash-lite`: Super Bowl and Miami weather questions called `web_search` and answered from grounded sources in about 3 s; a note request did not search. Grounded searches may be billed per query beyond the free tier.

## Limitations and documentation caveats

- Update: see "Hardware verification on Yusuf's Mac" above for the build, flash and playback that were observed later. Original note: no successful build of the integrated firmware was observed. `arduino-cli` was not on PATH when compilation was attempted. `docs/INTEGRATION.md` records a bundled Arduino IDE CLI path and missing third-party libraries; check that executable and its help before using it rather than assuming Arduino tooling is absent.
- Private `firmware/charm/config.h` was absent on this Windows checkout when checked. The hardware-test machine may have its own configuration.
- The current integrated firmware was not flashed or physically tested during this integration session. Speaker playback, reconnect behavior, microphone levels, and echo recovery remain unverified here.
- Live Gemini speech/model availability, Gmail authorization, Notion permissions, and quotas were not established by these regression tests.
- `README.md` contains historical contradictions: Pi-based setup, button versus voice-only language, and an old starter-code status. `docs/INTEGRATION.md` also includes historical/live-test claims that were not independently confirmed in this session. Use this handoff's evidence boundary when reporting readiness.
- The UNO Q LCD link is unfinished. Device microphone/button wiring is optional for the initial browser-microphone-to-speaker test, but required for those input modes.
- Earlier conversational claims about future Google Workspace MCP policy were not verified during this handoff. Do not treat them as authoritative requirements; consult current official documentation if that work is resumed. MCP migration is outside this integration.

## Next priorities

1. Done on the hardware machine (see above): firmware build with recorded versions.
2. Done with stubbed cloud calls: flash, `/charm` connection and typed-request playback. Still to do: the browser microphone to speaker with a real Gemini key.
3. Done for repeated replies and hub restarts. Still to do: hotspot (Wi-Fi) drop and rejoin. If microphone hardware is present, test push-to-talk and continuous wake separately, especially microphone recovery after playback.
4. Validate live cloud services explicitly with authorized accounts and read-only operations first. Any real send/write needs appropriate user approval.
5. Integrate the separate UNO Q LCD only if required for the demo; it is separate unfinished work, not a completed part of the speaker test path.

Keep the software regression suite passing, preserve unrelated teammate changes, and distinguish observed results from expected behavior in the next handoff.
