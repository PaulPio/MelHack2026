# AI integration: email agent and Hey Mel wake word

Status: done with open items

## Goal

Saying "Hey Mel" wakes the hub, it records the question, runs the Gemini agent with email tools,
answers by voice, and only sends mail after a spoken yes. A local demo mailbox keeps the stage
working offline.

## Context

- `hub/agent.py` — Gemini SDK, `SYSTEM_PROMPT` with `HEADLINE:` format, 6-turn history, `_watch()`
  emits tool events. Imports `google.genai` at module load.
- `hub/server.py` — `/charm` currently: `{"type":"start"}` → binary PCM → `{"type":"end"}`.
  `run_turn()` serialises turns; `turn_lock` guards them.
- `hub/speech.py` — `transcribe(pcm, rate)` and `synthesize(text)`; Gemini based.
- `hub/tools/__init__.py` — `TOOLS = [save_note, search_notes, daily_brief]`.
- `hub/tools/brief.py` — returns `"Email integration not connected yet."`.
- `hub/tools/notes.py` — the template for a new tool (typed, docstring, `config.DATA_DIR`).
- `hub/config.py` — imports `dotenv` at load; `DATA_DIR = hub/data`; `CHARM_RATE = 16000`.
- `firmware/charm/charm.ino` — streams only while the button is held (protocol at the top).
- `.gitignore` — `.env` and `hub/data/` are ignored: the key and runtime data stay out of git.
- `docs/PLAN.md` demo steps 1–3: daily brief, urgent email, save a note.

This machine: Python 3.14.4; `numpy` and `unittest` present; `google-genai`, `websockets`,
`python-dotenv` were **not installed**; no `hub/.env`. The person supplied a Gemini key, so T7
installed the deps, wrote the key to `hub/.env` (ignored) and made real calls. Tests stub `dotenv`
in `sys.modules`, so the suite runs with nothing installed.

Decisions: Mel is the build tool only. Wake word runs **on the hub** (energy gate + Gemini STT on a
closed utterance), so the firmware only has to stream continuously — that change belongs to the
hardware teammate and is handed over as a written contract in `docs/AI.md`. Email defaults to a
local demo mailbox; Gmail is used when a token exists. There is **no button**: the device is
voice-only, so the hub has no push-to-talk path at all. No dashboard redesign.

## Requirements

- R1. Saying "Hey Mel" starts a turn: the hub gates on audio energy, transcribes a rolling window,
  matches the phrase (tolerating "hey, mel" / "hey mel"), then records until silence and runs the turn.
- R2. Wake phrase, energy threshold and silence length come from `hub/.env` with working defaults.
- R3. Ambient audio that fails the energy gate makes no Gemini call; the hub ignores its own speaker
  output while speaking.
- R4. `list_email(query, limit)` / `read_email(message_id)` return id, from, subject, date, snippet,
  and a body truncated to 1500 characters.
- R5. Email works from a local demo mailbox with no credentials, and from Gmail when a token exists —
  same signatures.
- R6. `draft_email(to, subject, body)` returns a draft id; `send_email(draft_id)` refuses unless a
  pending send exists and the last user message was affirmative. Pending sends expire after 5 minutes.
- R7. `daily_brief()` includes unread count and top subjects when email is available, and still
  returns date/time/notes when it is not.
- R8. Email text given to the model is wrapped as untrusted data.
- R9. Pure logic is covered by `unittest` tests that pass on this machine with nothing installed.
- R10. The hub has no button path: `/charm` accepts continuous audio only, and the
  `start`/`end` push-to-talk messages are removed rather than kept as a fallback.
- R11. All work is on branch `feature/ai-wake-word`; `main` is not touched.

## Out of scope

- On-device wake word (ESP32 DSP), AEC and audio tuning: hardware teammate, contract documented.
- Gmail OAuth consent script, calendar, Notion, Obsidian, camera.
- Dashboard redesign, HTTPS/auth, deployment, commits to `main`.

## Plan

- [x] T1. Create and switch to `feature/ai-wake-word` (1 min).
  - Files: none (git state only)
  - Depends on: none
  - Check: `git branch --show-current` prints `feature/ai-wake-word`.
  - Result: PASS, `git checkout -b` → "Switched to a new branch 'feature/ai-wake-word'", branch printed.

- [x] T2. `hub/tools/email.py`: backend seam (`_load()` → demo mailbox or Gmail), `list_email`,
  `read_email`, `draft_email`, `send_email`, 1500-char truncation, untrusted wrapper. Demo data in
  `hub/data/mailbox.example.json`, copied to `hub/data/mailbox.json` on first use (7 min).
  - Files: `hub/tools/email.py` (new), `hub/data/mailbox.example.json` (new)
  - Depends on: T1
  - Check: `python -m unittest hub/tests/test_email.py -v` — list/read/draft on demo data,
    truncation, untrusted marker.
  - Result: PASS, 12 email tests green in `test_email_confirm.py`. Change: the seed moved to
    `hub/tools/demo_mailbox.json` because `hub/data/` is gitignored and would not be committed.

- [x] T3. Confirmation gate `hub/tools/confirm.py` (pending send, affirmative/negative detection,
  5-minute expiry) wired into `agent.py` and `send_email` (5 min).
  - Files: `hub/tools/confirm.py` (new), `hub/agent.py`
  - Depends on: T2
  - Check: `python -m unittest hub/tests/test_confirm.py -v` — refused with no pending action, after
    "no", after expiry; allowed after "yes". `agent.py` wiring is NEEDS PKG (T7 installs them).
  - Result: PASS, 9 gate tests green; then with the real model: draft → "Shall I send it?" →
    "Yes, send it." → `Sent to sam@team.example, subject Demo time.` and one line in
    `hub/data/outbox.jsonl`. Change: the model re-asked on "yes" instead of calling `send_email`,
    so `Agent.ask` now completes a confirmed send itself (still only on an affirmative).

- [x] T4. Register the tools and make the brief real (4 min).
  - Files: `hub/tools/__init__.py`, `hub/tools/brief.py`
  - Depends on: T3
  - Check: `python -m unittest hub/tests/test_brief.py -v` — mail present and mail disabled cases.
  - Result: PASS, 2 brief tests green; real run: "You have three unread emails, including updates
    on your demo slot and submission deadline".

- [x] T5. `hub/wake.py`: RMS energy gate, rolling transcript window, phrase match, silence-based end
  of speech, and the `idle → listening → thinking → speaking` state machine; `server.py` replaces
  the `start`/`end` push-to-talk handling on `/charm` with continuous audio only (7 min).
  - Files: `hub/wake.py` (new), `hub/server.py`, `hub/config.py`, `hub/events.py`,
    `hub/tests/test_wake.py` (new)
  - Depends on: T3
  - Check: `python -m unittest hub/tests/test_wake.py -v` on synthetic PCM with a stub transcriber —
    silence keeps the gate closed, the phrase wakes, trailing silence ends the turn.
  - Result: PASS, 8 wake tests green (two failed first: `strip_wake` ate the "?"; fixed by stripping
    only leading separators). `events.py` needed no change. Server booted: "Hub on
    ws://0.0.0.0:8765/charm", `GET /api/health` → 200
    `{"charm_connected": false, "status": "Idle", ...}`.

- [x] T6. `docs/AI.md`: wake word, email tools, confirmation rule, demo mailbox, Gmail on the Pi, and
  the firmware contract (stream continuously, ignore `start`/`end`). One README line (3 min).
  - Files: `docs/AI.md` (new), `README.md`
  - Depends on: T4, T5
  - Check: full suite green; grep `docs/AI.md` for every config key and function name it documents.
  - Result: PASS. Full suite 29 tests OK. `WAKE_PHRASE`, `WAKE_THRESHOLD`, `END_SILENCE_S` found in
    `config.py`; `list_email`, `read_email`, `draft_email`, `send_email` found in `email.py`.
    README steps 1–2 rewritten for voice and linked to `docs/AI.md`.

- [x] T7. Real-key verification: write the supplied key to `hub/.env` (ignored), install
  `hub/requirements.txt`, run the demo mailbox through `cli.py`, then one real Gemini turn (3 min).
  - Files: `hub/.env` (untracked)
  - Depends on: T4
  - Check: `python hub/cli.py "Give me my daily brief"` exits 0 and names a real email subject; a
    second run with `LLM_PROVIDER=demo` works with no key.
  - Result: PASS, three real Gemini calls exit 0 (brief, urgent-email, draft→yes→send). Corrected
    check: there is no `LLM_PROVIDER` in this design — the offline path is the demo mailbox, not a
    demo model, so the second half of the check does not apply. First attempt failed with
    `404 NOT_FOUND ... models/gemini-2.5-flash is no longer available to new users`; model names
    updated to `gemini-3.8-flash` in `.env`, `.env.example` and `config.py` defaults.

Timebox: 1 + 7 + 5 + 4 + 7 + 3 + 3 = 30 minutes. If it slips, T6 shrinks to the README line; code
first.

## Risks

- **Rotate the key.** It was pasted in chat; treat it as exposed. It goes only into `hub/.env`, which
  is gitignored, and should be replaced after the hackathon.
- **Voice-only means the firmware must change before the device works.** Until the hardware
  teammate changes the sketch to stream continuously (no button), there is no device path at all:
  only `cli.py` and the dashboard can drive the agent. The firmware contract is written for them,
  but nothing on the ESP32 in this repo is changed by this spec.
- **Hub-side STT per window costs latency.** Mitigated by the energy gate; it is one transcription
  per closed utterance, not per window. On the Pi, if it is slow, lower `END_SILENCE_S`.
- **Model names drift.** `gemini-2.5-flash` was already rejected mid-build; names stay in `.env` so
  they can be changed without touching code.
- **Prompt injection from email** — R8 wrapper plus the R6 gate; a message cannot trigger a send.

## Test plan

- `python -m unittest discover -s hub/tests -v` — whole suite, runs here with nothing installed.
- `python hub/cli.py "Give me my daily brief"` and `"...Anything urgent in my email?"` against the
  demo mailbox with the real key; two-turn draft → yes → send.
- `python hub/server.py` then `http://localhost:8765/api/health`.
- NEEDS PI + MIC: real "Hey Mel" round trip on the Raspberry Pi with the new firmware.
- No `pytest` installed and no test config: stdlib `unittest`, tests under `hub/tests/`.

## Outcome

### Changed

- `hub/tools/email.py` (new) — demo/Gmail backends, list/read/draft/send, truncation, untrusted wrapper.
- `hub/tools/confirm.py` (new) — pending-action gate, affirmatives, 5-minute expiry.
- `hub/tools/demo_mailbox.json` (new) — four demo emails, seeds `hub/data/mailbox.json`.
- `hub/wake.py` (new) — RMS gate, wake phrase matching, end-of-speech, turn state.
- `hub/tools/__init__.py` — four email tools registered.
- `hub/tools/brief.py` — unread count and subjects, graceful fallback.
- `hub/agent.py` — Mel persona and email rules, records each turn for the gate, completes a
  confirmed send itself.
- `hub/server.py` — continuous audio on `/charm` via `WakeDetector`; `start`/`end` handling removed.
- `hub/config.py` — `WAKE_PHRASE`, `WAKE_THRESHOLD`, `END_SILENCE_S`; model defaults updated.
- `hub/.env.example`, `hub/.env` (untracked) — wake keys, corrected model names, key.
- `hub/tests/` (new) — `_bootstrap.py`, `test_email_confirm.py`, `test_brief.py`, `test_wake.py`.
- `docs/AI.md` (new) — wake word, email tools, confirmation rule, Gmail setup, firmware contract.
- `README.md` — voice-first steps and a link to `docs/AI.md`.
- `specs/ai-integration.md` — this file.

### Verified

- R1 — `test_wake.py`: wake alone → `wake` event, next utterance → command; wake plus question in
  one phrase → command with the phrase stripped.
- R2 — `config.py` reads all three keys from env; grep found them.
- R3 — `test_silence_is_never_transcribed` (0 transcriber calls over 200 silent chunks) and
  `test_ignores_audio_while_thinking`.
- R4, R5, R8 — email tests: demo listing, query filter, 1500-char truncation, untrusted markers.
- R6 — gate tests (missing/mismatch/expired/denied/yes) plus the real two-turn run that sent.
- R7 — brief tests for both cases, plus the real brief naming the unread subjects.
- R9 — 29 tests pass with `python -m unittest discover -s hub/tests` (stdlib only).
- R10 — server boots with the new handler; `/api/health` returns 200; no `start`/`end` branches.
- R11 — branch `feature/ai-wake-word`; `git status` shows no change on `main`.
- Real Gemini calls — brief, urgent email, draft → yes → send; outbox line written.

### UNVERIFIED

- Gmail backend live: no `hub/data/token.json` and no OAuth client exists here, so only the demo
  mailbox was exercised. `_gmail()` was not run.
- "Hey Mel" with a real microphone on the Raspberry Pi: no Pi, mic or continuous firmware here.
  `wake.py` is proven only on synthetic PCM with a stub transcriber.
- Text-to-speech of a reply: `synthesize()` was not called (no `--speak` run).
- Dashboard rendering of the new tool events and confirmation: not opened in a browser.

### Open

1. Hardware teammate: switch `charm.ino` to continuous 16 kHz streaming (contract in
   `docs/AI.md`); until then the device path is dead.
2. Rotate the Gemini key that was pasted in chat.
3. Optional: create the OAuth client and `hub/data/token.json` for real Gmail.
4. Tune `WAKE_THRESHOLD` in the room it will be demoed in.
5. Not committed: nothing was committed, per the plan.
