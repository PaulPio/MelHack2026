// Copy this file to config.h and fill it in. config.h is gitignored.
#pragma once

// Network: use your own hotspot so event Wi-Fi can't block the Charm-to-hub link.
#define WIFI_SSID     "your-hotspot"
#define WIFI_PASSWORD "your-password"

// Hub: the Raspberry Pi's IP (run `hostname -I` on the Pi) and server port.
#define HUB_HOST "192.168.1.50"
#define HUB_PORT 8765
#define HUB_PATH "/charm"

// Pins (classic ESP32 DevKit). Change these for an S3/C3 board.
#define PIN_BUTTON  27
#define PIN_I2S_BCK 14   // mic SCK + amp BCLK
#define PIN_I2S_WS  13   // mic WS  + amp LRC
#define PIN_MIC_SD  33   // INMP441 SD
#define PIN_AMP_DIN 32   // amp DIN
#define PIN_SDA     21
#define PIN_SCL     22
#define PIN_BUZZER  19

// LCD1602 I2C address: usually 0x27 or 0x3F. Run an I2C scan if unsure.
#define LCD_ADDR 0x27

// Mic gain: right-shift applied to the 32-bit mic sample. Lower = louder.
#define MIC_SHIFT 14
