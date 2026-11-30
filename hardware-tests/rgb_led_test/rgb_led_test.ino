// Pocket AI Charm hardware test 1: onboard RGB LED + serial.
// Board: ESP32-S3 N16R8, nothing connected except USB-C.
//
// Cycles the onboard addressable RGB LED red -> green -> blue, one second each,
// and prints the colour to Serial at 115200 baud. The LED is on GPIO48 on
// ESP32-S3-DevKitC-1 v1.0 and GPIO38 on v1.1, so this drives both pins with the
// same colour. Both are free on an N16R8 (octal PSRAM uses GPIO35-37).

const uint8_t LED_PINS[] = {48, 38};
const uint8_t BRIGHTNESS = 40;  // 0-255; keep low, these LEDs are very bright

struct Colour {
  const char *name;
  uint8_t r, g, b;
};

const Colour COLOURS[] = {
  {"RED", BRIGHTNESS, 0, 0},
  {"GREEN", 0, BRIGHTNESS, 0},
  {"BLUE", 0, 0, BRIGHTNESS},
};

uint32_t cycle = 0;

void setLed(const Colour &c) {
  for (uint8_t pin : LED_PINS) rgbLedWrite(pin, c.r, c.g, c.b);
}

void setup() {
  Serial.begin(115200);
  // Native USB CDC: give the host up to 3 s to open the port so the banner is not lost.
  uint32_t start = millis();
  while (!Serial && millis() - start < 3000) delay(10);

  Serial.println();
  Serial.println("=== Pocket AI Charm: RGB LED test ===");
  Serial.printf("Chip: %s rev %d, %d cores @ %lu MHz\n", ESP.getChipModel(), ESP.getChipRevision(),
                ESP.getChipCores(), (unsigned long)ESP.getCpuFreqMHz());
  Serial.printf("Flash: %lu MB\n", (unsigned long)(ESP.getFlashChipSize() / (1024 * 1024)));
  Serial.printf("PSRAM: %lu KB (%s)\n", (unsigned long)(ESP.getPsramSize() / 1024),
                psramFound() ? "found" : "NOT found");
  Serial.println("Driving RGB LED on GPIO48 and GPIO38");
}

void loop() {
  const Colour &c = COLOURS[cycle % 3];
  setLed(c);
  Serial.printf("[%lu] LED: %s\n", (unsigned long)cycle, c.name);
  cycle++;
  delay(1000);
}
