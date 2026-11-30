# Pocket AI Charm: hardware plan for a 3-hour hackathon

Offline copy of the plan doc, as of 2026-11-29. Diagrams are in `diagrams/`: `architecture.png` and `charm-wiring.png`.

## The pick and the demo

This version is built around one idea: a pocket voice device you press, talk to, and get things done by an agent. The agent lives on the Arduino UNO Q and reaches your email, notes and other apps through integrations. The hackathon is for adding integrations, with two people on hardware and two on code. The Charm becomes a desk puck instead of a keychain, because the kit parts are bigger than the first design assumed. These are my calls, so change any of them.

- **Hub:** Arduino UNO Q. Its Linux side runs the voice bridge and the agent runtime, and holds the API keys.
- **Charm:** spare ESP32 with an I2S mic, the kit's DAC and amplifier for sound out, the kit's LCD1602 for status text, and one push-to-talk button.
- **Brain:** a cloud LLM with tool calls (OpenCode Go, Gemini or OpenRouter), plus a speech-to-text and text-to-speech service. Nothing heavy runs on the ESP32.
- **Integrations:** each one is a tool the agent can call, ideally an MCP server: email, a daily brief, Notion, Obsidian, and whatever else the team adds.
- **Not used:** the second spare ESP32, LED module, relay and motor, servo, DHT11 and motion sensor. The camera board is optional.

**One purchase:** Your part list has no microphone, so plan on an I2S MEMS mic breakout (INMP441 or similar). The fallback is in Risks.

**Confirmed from your part list:** the kit is the ESP32-WROVER edition with a camera and a speaker, and it has no microphone.

### Demo script (about 3 minutes)

| Step | You say | What happens |
|---|---|---|
| 1 | "Give me my daily brief." | The agent gathers what your email and notes integrations return, the LLM summarizes it, the Charm speaks it and the LCD shows a short headline. |
| 2 | "Anything urgent in my email?" | The email integration lists new messages, the agent picks the important ones and the Charm reads them out. |
| 3 | "Save a note: call the printer on Monday." | The agent writes the note to Notion or Obsidian and the Charm confirms. |
| 4 | "Find my notes on the hackathon." | The agent searches your notes and the Charm reads back the best match. |
| 5 (live on the day) | Whatever the team just added | Shows a new integration, built during the 3 hours, working by voice. |

## Architecture

The Charm sends audio to the hub. The hub turns it into text, runs the agent, and speaks the reply back. The agent calls the cloud LLM and your integrations.

![Architecture](diagrams/architecture.png)

Read it as one tap: audio goes to the hub, the agent decides which integration to call, the LLM writes the answer, and the spoken reply comes back. The hub holds the API keys, so the Charm stays simple. The highlighted box is where new work goes during the hackathon: adding an integration means adding one more MCP server to the agent.

### Agent runtime: pick one

The runtime is the loop that calls the LLM and runs tools. Two ready-made options exist, and writing your own is the fallback. I have not tested any of them on the UNO Q, so try one on the bench before the event.

| Option | What it is | Check before relying on it |
|---|---|---|
| Hermes Agent | Open-source personal agent from Nous Research with MCP support, built-in scheduling for briefs, and voice mode. Works with OpenRouter and any OpenAI-compatible endpoint, which should include OpenCode Go (untested). | Its voice mode targets the CLI, Telegram and Discord, so you still need a bridge from the Charm. Confirm it can take text from your own client. |
| OpenClaw | Open-source agent gateway (Node.js) with skills and MCP integrations. Guides run it on a Raspberry Pi with the models in the cloud. | Guides recommend 4 GB or more of RAM and mention 1 GB as a floor, so check how much your UNO Q has. Skills with native binaries need ARM64 builds. |
| Your own loop | A short Python or Node script: send the transcript to the LLM, call tools through an MCP client, return the text. | More code to write, but you control everything, and the integrations are the same MCP servers. |

## Parts: what you own and the one gap

Everything except one microphone breakout is already in your hands. The kit items below come from Freenove's [tutorial chapter list](https://docs.freenove.com/projects/fnk0047/en/latest/fnk0047/codes/C/Preface.html), so check your box against them.

### Already owned

| Part | Qty | Role |
|---|---|---|
| [Arduino UNO Q](https://www.cnx-software.com/2025/10/07/qualcomm-acquires-arduino-introduces-arduino-uno-q-dual-brain-sbc/) | 1 | Hub. Runs the voice bridge and the agent. 5 V USB-C power. |
| Spare ESP32 board | 1 | The Charm. A second spare stays in reserve. |
| Breadboard, jumper wires (M-M, F-F, F-M), push buttons with big caps, resistors, one USB cable (kit) | 1 set | All wiring, no soldering |
| LCD1602 (kit) | 1 | The Charm's status display |
| Audio Converter & Amplifier module and speaker (kit) | 1 each | The Charm's sound out |
| Buzzer (kit) | 1 | Error beeps (optional) |
| Freenove ESP32-WROVER board with camera (kit) | 1 | Optional: a "what do you see?" tool for the agent |

### Buy or borrow

| Part | Qty | Why |
|---|---|---|
| I2S MEMS mic breakout (INMP441 or similar) | 1 | Your part list has no microphone, and the Charm needs one. |
| M2 × 8 mm screws | 4 | Close the printed shell. Your part list has none. Tape the seam if you skip them. |
| Double-sided foam tape or hot glue | 1 | Holds the LCD, mic and speaker in the shell. |
| USB power for two boards | 2 | UNO Q and Charm, plus the camera board if you use it. The kit has only one USB cable, so you need more. A multi-port charger works. |
| Travel router or phone hotspot | 1 | Your own network, so event Wi-Fi rules can't break the demo. |

## Pin map and wiring

These are my pin picks for the Charm's standard ESP32 DevKit board. A script (`tools/pincheck.py`) checked the map for duplicate pins, flash pins (6–11), strapping pins (0, 2, 5, 12, 15), input-only pins used as outputs, and the PSRAM pins (16, 17) that WROVER modules use, and found no problems. I have not wired this on a bench, so test each block alone before combining them.

### Charm (spare ESP32 DevKit)

| Signal | GPIO | Connects to |
|---|---|---|
| Button | 27 | One leg to the pin, other leg to GND (internal pull-up) |
| I2S bit clock | 14 | Mic SCK and amplifier BCLK |
| I2S word select | 13 | Mic WS and amplifier LRC |
| Mic data in | 33 | INMP441 SD |
| Speaker data out | 32 | Amplifier DIN |
| I2C SDA | 21 | LCD1602 backpack SDA |
| I2C SCL | 22 | LCD1602 backpack SCL |
| Buzzer | 19 | Active buzzer, wired as in the kit's Buzzer chapter (7) |

- **Mic:** power it from 3V3 only, tie its L/R pin to GND so it uses the left channel.
- **Shared clock:** the mic and the amplifier share one clock, so run both at one sample rate. I pick 16 kHz and have the hub resample the spoken reply to match.
- **LCD1602:** power it from the 5 V pin. The I2C address is usually 0x27 or 0x3F, so run an I2C scan first. If the text is blank, turn the contrast knob on the back.
- **Audio module:** these pins assume an I2S amplifier, and I have not confirmed the kit's Audio Converter & Amplifier is one. I found no spec for it. Wire it the way the kit's Chapter 29 does and note which pins that example uses. If it turns out to be analog, GPIO25 is left free so the ESP32's built-in DAC can drive it at lower quality, and a MAX98357A is the clean fix.

### Camera board (optional)

No wiring: flash the kit's camera example as it comes. The camera uses most of that board's pins, so don't connect anything else to it.

## Wiring diagrams

This draws every wire in the Charm's pin map above. Lines are signal wires. Power and ground are listed inside each box.

![Charm wiring](diagrams/charm-wiring.png)

The mic and the audio module share the clock wires on GPIO14 and GPIO13. Every other part has its own pin.

Wire and test one block at a time before adding the next.

## Enclosure: new shell for the kit parts

The printable shell files are in `3d-models/` (see its README for print order and settings). It is a 110 × 92 × 34 mm box in two shells joined with four M2 × 8 screws, plus a tilt dock and a small fit coupon.

- **Front shell:** LCD1602 window and pocket, mic hole and pocket, a cradle for the kit's 12 × 12 mm big button with its cap, and a speaker ring with a grille.
- **Back shell:** a corral for the ESP32 board with a USB opening in the left wall. Tape the audio module to the back wall.
- **Dock:** 15° tilt stand with a low front lip, open on the left for the USB plug.
- **Fit coupon:** a short print with the LCD, mic and button features. Print it first.

All sizes are standard sizes, not measured on your parts: LCD1602 PCB 80 × 36 mm, ESP32 board envelope 55 × 28.5 mm, mic breakout 14 × 14 mm, button 12 × 12 mm, and a 40 mm speaker. The speaker size is a guess, so measure the kit speaker and set `SPK_D` in the script. The CAD check found no overlaps between these parts and the shells, and the USB opening clears the connector. I have not printed it.

If the print is not ready in time, the breadboard-on-cardboard version still demos the same.

## Build ahead vs the 3 hours

Prove the hardware and one voice round trip on your bench before the event, so the 3 hours go to integrations and the demo. Confirm the hackathon allows pre-built hardware first (see Risks).

### Before the event

- Ask the organizers whether pre-built hardware and a pre-written voice loop are allowed.
- Order the I2S mic now so it arrives in time.
- Note the exact board name of the spare ESP32, and test the Audio Converter & Amplifier with the kit's Chapter 29 example to see how it connects.
- Flash the Charm and test each part alone: the LCD1602 (run an I2C scan first), the button, the buzzer, the mic, and sound out.
- Get one voice round trip working on your home Wi-Fi: tap, speech to text, LLM, spoken reply.
- Set up the UNO Q: App Lab, your chosen agent runtime, and the API keys in environment variables.
- Add one integration end to end (for example read-only email), so the team knows the pattern for adding the rest.
- If you use the camera board, flash the kit's camera example and confirm a still image opens in a laptop browser.
- Run the whole rig for 30 minutes on USB power with no changes.
- Pack the travel router or hotspot, USB cables, a power strip, spare jumper wires and foam tape.

### During the 3 hours

| Time | Hardware pair (2) | Software pair (2) |
|---|---|---|
| 0:00–0:20 | Power on, join your own network, and confirm the Charm connects to the hub. | Start the agent runtime and confirm a voice round trip works with the real keys. |
| 0:20–1:00 | Mount the parts in the shell or on the breadboard. Make the button reliable for push to talk. | First integrations: email and the daily brief, as tool calls. |
| 1:00–1:45 | Show listening, thinking and speaking on the LCD1602. | Add Notion and Obsidian. Write the system prompt. |
| 1:45–2:15 | Tune audio quality and volume. Add error beeps and spoken error messages. | Add another integration, or the camera question. Make the agent confirm before it sends or writes anything. |
| 2:15–2:45 | Polish and record a backup video of the full demo. | Polish and record a backup video of the full demo. |
| 2:45–3:00 | Rehearse the demo twice. No new features. | Rehearse the demo twice. No new features. |

## Risks, fallbacks and safety

The biggest risks are the missing mic, the audio module type, the speech services, the event network and the rules on pre-built hardware, and each has a fallback below. Nothing here has been built or flashed yet, so the pin map and firmware choices are untested.

| Risk | What to do |
|---|---|
| Event Wi-Fi isolates devices or blocks the Charm-to-hub link | Run your own network: a travel router or phone hotspot that the Charm and hub join. |
| Cloud LLM is slow or down | Keep a typed-prompt path on the hub, a second provider key ready, and a recorded backup video. |
| The LLM provider has no speech | OpenCode Go serves text models, and audio support on OpenRouter depends on the model. Add a speech-to-text and text-to-speech service, or use Gemini for speech (it accepts audio, as far as I know). |
| The agent runtime does not fit the UNO Q or is awkward to drive from the Charm | Fall back to your own short loop with an MCP client. The integrations are the same MCP servers either way. |
| An integration acts on hostile or mistaken input, such as an instruction hidden in an email | Start with read-only access, make the agent confirm before it sends or writes anything, bind any agent gateway to localhost, and install only skills you trust. |
| The mic does not arrive | Use a phone as the mic: the hub serves a page and the phone records. Browsers allow mic access only on HTTPS or localhost, so serve the page from the hub over HTTPS with a self-signed certificate. Plain http on the LAN will not work. |
| The kit's audio module is not I2S | Buy a MAX98357A amplifier breakout, or use GPIO25 (the ESP32's built-in DAC) with the analog module. The DAC route sounds worse. |
| A spare is not a classic ESP32 | The pin map assumes classic DevKits. If a spare is an S3, C3 or another variant, send me the board name and I will remap it. |
| LCD1602 is too small for replies | It shows 2 lines of 16 characters. Show a short status there and speak the full answer. |
| Voice firmware eats the 3 hours | Write your own sketch that streams I2S audio to the hub over WebSocket. [xiaozhi-esp32](https://github.com/78/xiaozhi-esp32) is MIT-licensed voice chatbot firmware with device control, but from what I read it targets ESP32-S3 boards, so check its board list against your spares before relying on it. I have not tested it. |
| Hackathon bans pre-built work | Ask first. If needed, bring only the hardware and write the agent, tools and prompts on site. |

### Safety

- **Keys and audio:** keep API keys on the hub, never in the ESP32 firmware. Audio goes to a cloud service after each tap, so tell people nearby.
- **Real accounts:** the agent can read your email and notes. On stage, use a test inbox and a demo workspace, and give each integration the narrowest access it needs.

### Sources

- [Freenove FNK0047 tutorial chapters](https://docs.freenove.com/projects/fnk0047/en/latest/fnk0047/codes/C/Preface.html): the kit's parts and example projects. It lists no microphone or I2S project.
- [Freenove I2C LCD1602 chapter](https://docs.freenove.com/projects/fnk0025/en/latest/fnk0025/codes/c-lang/LCD1602.html): from their Raspberry Pi kit docs, so I assume your ESP32 kit's module matches. It uses a PCF8574 backpack at address 0x27 or 0x3F.
- [DFRobot MAX98357A module wiki](https://wiki.dfrobot.com/dfr0954): the I2S amplifier fallback, 3.3–5 V, 1.8 W into 8 Ω.
- [CNX Software on the Arduino UNO Q](https://www.cnx-software.com/2025/10/07/qualcomm-acquires-arduino-introduces-arduino-uno-q-dual-brain-sbc/): UNO Q specs
- [xiaozhi-esp32 on GitHub](https://github.com/78/xiaozhi-esp32): supported boards, MCP device control, server options
- [Hermes Agent integrations](https://hermes-agent.nousresearch.com/docs/integrations/): MCP servers and voice features
- [OpenClaw on Raspberry Pi](https://docs.openclaw.ai/install/raspberry-pi.md): running the gateway with cloud models
- [OpenCode Go](https://opencode.ai/docs/en/go/): the subscription and its OpenAI-style chat completions endpoint
