# Hardware build, step by step

> **Superseded in part (2026-11-30).** The team dropped the Raspberry Pi: the hub runs on a Mac, the ESP32 drives only the amp and speaker (BCK 14, WS 13, DIN 32, power from VIN, no MCLK), and the LCD is on an Arduino UNO Q at 5V. See [INTEGRATION.md](INTEGRATION.md) and [../hardware-tests/SETUP_LOG.md](../hardware-tests/SETUP_LOG.md). The steps below are kept for the full Charm build.

Build and test one block at a time. Unplug USB before changing any wire. Pin numbers assume a classic ESP32 DevKit; if yours is an S3 or C3, stop and remap first.

## 0. Gather

- ESP32 DevKit + USB data cable (not charge-only)
- Raspberry Pi 3 + microSD (16 GB+) + 5 V / 2.5 A micro-USB supply
- INMP441 I2S mic
- Kit Audio Converter & Amplifier + speaker (or a MAX98357A)
- LCD1602 with I2C backpack (4 pins: GND, VCC, SDA, SCL)
- Push button, active buzzer, breadboard, jumper wires
- Phone hotspot

## 1. Set up the Mac (once)

1. Install the Arduino IDE 2 from arduino.cc.
2. Settings → *Additional boards manager URLs*: add
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
3. Boards Manager: install **esp32 by Espressif Systems** (3.x).
4. Library Manager: install **WebSockets** (Markus Sattler) and **LiquidCrystal I2C** (Frank de Brabander).
5. If the board does not show a port, install the USB driver for its chip (CP210x or CH340, printed on the chip next to the USB socket).

## 2. Blink test (ESP32 alone)

1. Plug the ESP32 into the Mac. Tools → Board → *ESP32 Dev Module*; Tools → Port → the `cu.usbserial…` / `cu.wchusbserial…` port.
2. File → Examples → 01.Basics → Blink. Upload. Use `LED_BUILTIN` or `2`.
3. If upload hangs on "Connecting…", hold the **BOOT** button until it starts writing.

Pass: the on-board LED blinks. Write down the exact board name printed on it.

## 3. Breadboard rails

1. Put the ESP32 across the breadboard's center gap.
2. ESP32 **3V3** → one red rail (call it *3V3 rail*).
3. ESP32 **5V / VIN** → the other red rail (*5V rail*).
4. ESP32 **GND** → both blue rails.

## 4. LCD1602

| LCD pin | Goes to |
| --- | --- |
| GND | GND rail |
| VCC | 5V rail |
| SDA | GPIO21 |
| SCL | GPIO22 |

Test with this I2C scan (new sketch, upload, Serial Monitor at 115200):

```cpp
#include <Wire.h>
void setup() {
  Serial.begin(115200);
  Wire.begin(21, 22);
}
void loop() {
  for (byte a = 1; a < 127; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0) Serial.printf("Found 0x%02X\n", a);
  }
  Serial.println("--");
  delay(2000);
}
```

Pass: it prints `Found 0x27` or `Found 0x3F`. Put that value in `LCD_ADDR` in `config.h`. If the screen shows only blocks or nothing later, turn the blue contrast knob on the back with a small screwdriver.

## 5. Button and buzzer

- Button: one leg → **GPIO27**, the opposite leg → GND rail. (Use legs on opposite sides of the button so it actually switches.)
- Buzzer: **+** (longer leg) → **GPIO19**, **−** → GND rail.

Test:

```cpp
void setup() { pinMode(27, INPUT_PULLUP); pinMode(19, OUTPUT); }
void loop() { digitalWrite(19, digitalRead(27) == LOW); }
```

Pass: the buzzer sounds only while you hold the button.

## 6. Speaker output

First find out what the kit audio module is: run the kit's **Chapter 29** example and note which pins it uses.

- If it has pins named **BCLK / LRC (or WS) / DIN** it is I2S. Wire:

  | Amp pin | Goes to |
  | --- | --- |
  | VIN / VCC | 5V rail |
  | GND | GND rail |
  | BCLK | GPIO14 |
  | LRC / WS | GPIO13 |
  | DIN | GPIO32 |

  Speaker to the amp's speaker terminals.
- If it has a single analog input instead, it is not I2S: use a MAX98357A wired as above, or tell the software pair to switch to the ESP32 DAC on GPIO25.

Test: flash `firmware/charm/charm.ino` later (step 9) and send a reply; or use the kit's example for a quick tone.

## 7. Microphone (INMP441)

| Mic pin | Goes to |
| --- | --- |
| VDD | **3V3 rail** (never 5V) |
| GND | GND rail |
| L/R | GND rail (left channel) |
| SCK | GPIO14 (shared with amp BCLK) |
| WS | GPIO13 (shared with amp LRC) |
| SD | GPIO33 |

GPIO14 and GPIO13 each now have two wires: one to the mic, one to the amp. That is intended.

## 8. Raspberry Pi hub

1. On the Mac, open Raspberry Pi Imager: Device *Raspberry Pi 3*, OS *Raspberry Pi OS Lite (64-bit)*, your microSD.
2. Edit settings: hostname `charmhub`, a username and password, Wi-Fi = your phone hotspot, and enable SSH.
3. Write the card, put it in the Pi, power it on, wait 2 minutes.
4. With the Mac on the same hotspot: `ssh <user>@charmhub.local`
5. On the Pi:
   ```bash
   sudo apt update && sudo apt install -y git python3-venv
   git clone https://github.com/PaulPio/MelHack2026.git
   cd MelHack2026/hub
   python3 -m venv .venv && . .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env && nano .env     # paste GEMINI_API_KEY, save
   python cli.py "What time is it?"      # agent test, no hardware
   hostname -I                           # write down the IP
   python server.py
   ```

Pass: `cli.py` prints an answer, and `server.py` says `Hub listening on ws://0.0.0.0:8765/charm`.

## 9. Flash the Charm

1. Copy `firmware/charm/config.example.h` to `firmware/charm/config.h`.
2. Fill in `WIFI_SSID`, `WIFI_PASSWORD` (the hotspot), `HUB_HOST` (the Pi's IP from step 8) and `LCD_ADDR` (from step 4).
3. Open `firmware/charm/charm.ino` in the Arduino IDE and upload.
4. Open the Serial Monitor at 115200.

Pass: the LCD goes `Wi-Fi...` → `Hub...` → `Ready / Hold to talk` with one short beep, and the Pi logs `Charm connected`.

## 10. First voice round trip

1. Hold the button, say "What time is it?", release.
2. LCD: `Listening...` → `Hearing you...` → `Thinking...` → a headline, and the speaker answers.

| Symptom | Fix |
| --- | --- |
| Pi logs `heard: ''` or LCD says *Didn't catch that* | Mic too quiet: lower `MIC_SHIFT` to 12 in `config.h`. Check VDD is 3V3 and L/R is on GND. |
| Loud noise or clipping in what the Pi hears | Raise `MIC_SHIFT` to 15–16. |
| No sound from speaker | Check amp power is 5V, DIN on GPIO32, speaker wires on the amp. Confirm the module is I2S (step 6). |
| LCD says `No hub` | Pi and ESP32 must be on the same hotspot; check `HUB_HOST`; is `server.py` running? |
| Three beeps + `Error:` | Read the Pi's log; usually the API key or a model name in `hub/.env`. |

## 11. Before demo day

- Run the whole rig for 30 minutes on USB power without touching it.
- Tape the breadboard to a piece of cardboard and label the button.
- Record a backup video of the demo.
- Pack: hotspot phone, 2+ USB cables, Pi power supply, spare jumpers, tape.
