// Pocket AI Charm hardware test: speaker through the Freenove ES7148 I2S amplifier.
// Board: classic ESP32 (ESP32-D0WD-V3). Plays a 440 Hz tone for 1 s, silence for 1 s, repeat.
//
// Wiring (same pins as firmware/charm/config.example.h):
//   amp BCK / BCLK      -> GPIO14
//   amp LCK / WS / LRCK -> GPIO13
//   amp DIN             -> GPIO32
//   amp SCK / MCLK      -> GPIO0   (only if the module has this pin)
//   amp VCC -> 5V, amp GND -> GND
#include <ESP_I2S.h>

const int PIN_BCK = 14, PIN_WS = 13, PIN_DIN = 32, PIN_MCLK = 0;
const uint32_t RATE = 16000;
const float FREQ = 440.0f;
const int16_t VOLUME = 6000;  // out of 32767; keep it moderate for a small speaker

I2SClass i2s;
int16_t frame[256 * 2];  // stereo: left, right
float phase = 0;

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n=== Pocket AI Charm: speaker test ===");
  i2s.setPins(PIN_BCK, PIN_WS, PIN_DIN, -1, PIN_MCLK);
  if (!i2s.begin(I2S_MODE_STD, RATE, I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO)) {
    Serial.println("I2S init FAILED");
    while (true) delay(1000);
  }
  Serial.println("I2S ready: BCK=14 WS=13 DIN=32 MCLK=0, 16 kHz stereo");
}

void play(bool on, uint32_t ms) {
  uint32_t end = millis() + ms;
  const float step = 2 * PI * FREQ / RATE;
  while (millis() < end) {
    for (int i = 0; i < 256; i++) {
      int16_t s = on ? (int16_t)(sinf(phase) * VOLUME) : 0;
      phase += step;
      if (phase > 2 * PI) phase -= 2 * PI;
      frame[2 * i] = s;      // left
      frame[2 * i + 1] = s;  // right
    }
    i2s.write((uint8_t *)frame, sizeof(frame));
  }
}

void loop() {
  Serial.println("TONE 440 Hz");
  play(true, 1000);
  Serial.println("silence");
  play(false, 1000);
}
