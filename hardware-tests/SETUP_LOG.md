# ESP32-S3 setup log

Mac: MacBook Air M4 (arm64), macOS 15.6. Board: ESP32-S3 N16R8 (16 MB QIO flash, 8 MB octal PSRAM).

## 2026-11-30

### Found already installed
- Homebrew at `/opt/homebrew/bin/brew`
- Arduino IDE 2 at `/Applications/Arduino IDE.app`
- ESP32 Arduino core `esp32:esp32` 3.3.12 (latest), in `~/Library/Arduino15/packages/esp32`
- Arduino AVR core 1.8.8

### Installed
- `arduino-cli` 1.6.0 with `brew install arduino-cli`. Uses the same `~/Library/Arduino15` folder as the IDE, so both see the same cores and libraries.

### Configuration changes
- Created `~/Library/Arduino15/arduino-cli.yaml` (`arduino-cli config init`).
- Added the Espressif board manager URL to it:
  `https://espressif.github.io/arduino-esp32/package_esp32_index.json`

### Board settings (checked with `arduino-cli board details -b esp32:esp32:esp32s3`)

| Setting | Value | FQBN option |
| --- | --- | --- |
| Board | ESP32S3 Dev Module | `esp32:esp32:esp32s3` |
| Flash Size | 16MB | `FlashSize=16M` |
| Flash Mode | QIO 80MHz (N16R8 flash is quad, only PSRAM is octal) | `FlashMode=qio` |
| PSRAM | OPI PSRAM | `PSRAM=opi` |
| Partition Scheme | 16M Flash (3MB APP/9.9MB FATFS) | `PartitionScheme=app3M_fat9M_16MB` |
| CPU Frequency | 240MHz (WiFi) | `CPUFreq=240` |
| Upload Speed | 115200 | `UploadSpeed=115200` |
| USB Mode | Hardware CDC and JTAG | `USBMode=hwcdc` |
| USB CDC On Boot | Enabled for the native USB port, Disabled for the UART/COM port | `CDCOnBoot=cdc` / `CDCOnBoot=default` |

Full FQBN (native USB port):

```
esp32:esp32:esp32s3:FlashSize=16M,FlashMode=qio,PSRAM=opi,CPUFreq=240,UploadSpeed=115200,USBMode=hwcdc,CDCOnBoot=cdc,PartitionScheme=app3M_fat9M_16MB
```

### RGB LED
- Core variant `variants/esp32s3/pins_arduino.h` defines `PIN_RGB_LED 48` (`RGB_BUILTIN`).
- DevKitC-1 v1.1 boards use GPIO38. The test drives both; GPIO35-37 are reserved for octal PSRAM and are not touched.

### Test sketch
- `hardware-tests/rgb_led_test/rgb_led_test.ino`
- Compiled: 303,540 bytes (9% of 3 MB app), 22,816 bytes RAM.

## 2026-11-30 (afternoon): UNO Q + classic ESP32, no Pi

### Installed
- `arduino:zephyr` 1.1.0 (Arduino UNO Q core) with `arduino-cli core install arduino:zephyr`.
- Libraries: `LiquidCrystal I2C` 1.1.2, `WebSockets` 2.7.2.
- Hub Python environment at `hub/.venv` (`pip install -r hub/requirements.txt`).

### Configuration changes
- Mac Wi-Fi "iPhone (263)": IPv4 set **manually** to 172.20.10.12 / 255.255.255.240, router 172.20.10.1 (done by the user in System Settings; the hotspot otherwise gave the Mac IPv6 only). Undo: set Configure IPv4 back to Using DHCP.
- `firmware/charm/config.h` (gitignored): hotspot name, password (typed by the user), `HUB_HOST "172.20.10.12"`.

### Hardware results
- UNO Q (`arduino:zephyr:unoq`, /dev/cu.usbmodem…): uploads over USB-C work. LCD1602 I2C found on the bus; text only readable with VCC on **5V** (faint on 3.3V). Test: `hardware-tests/unoq_parts_test`. The UNO Q Arduino core has no I2S library.
- ESP32 (classic ESP32-D0WD-V3, CP2102, /dev/cu.usbserial-0001, FQBN `esp32:esp32:esp32`): Freenove ES7148 amp + speaker work on BCK=GPIO14, WS=GPIO13, DIN=GPIO32, VCC=VIN, no MCLK. Test: `hardware-tests/esp32_speaker_test`.
- ESP32 running `firmware/charm` joins the hotspot (172.20.10.3) and connects to the hub on the Mac; a reply sent from the dashboard side was streamed to it.
