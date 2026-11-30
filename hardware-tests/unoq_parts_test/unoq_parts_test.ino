// UNO Q parts test: LCD1602 (I2C), button on D2, active buzzer on D8.
// - Finds the LCD at 0x27 or 0x3F and shows "Charm ready".
// - Press the button: buzzer beeps and the LCD counts presses.
// - Built-in LED blinks every second so you know the sketch is running.
#include <Wire.h>
#include <LiquidCrystal_I2C.h>

const int PIN_BUTTON = 2;
const int PIN_BUZZER = 8;

LiquidCrystal_I2C *lcd = nullptr;
uint8_t lcdAddr = 0;
int presses = 0;
bool lastBtn = HIGH;
unsigned long lastBlink = 0;

bool found(uint8_t a) { Wire.beginTransmission(a); return Wire.endTransmission() == 0; }

void beep(int ms) { digitalWrite(PIN_BUZZER, HIGH); delay(ms); digitalWrite(PIN_BUZZER, LOW); }

void setup() {
  Serial.begin(115200);
  pinMode(LED_BUILTIN, OUTPUT);
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  pinMode(PIN_BUZZER, OUTPUT);
  Wire.begin();
  // Scan the whole I2C bus; PCF8574 backpacks sit at 0x20-0x27, PCF8574A at 0x38-0x3F.
  for (uint8_t a = 0x08; a < 0x78; a++) {
    if (found(a)) {
      Serial.print("I2C device at 0x"); Serial.println(a, HEX);
      if (!lcdAddr && a >= 0x20 && a <= 0x3F) lcdAddr = a;
    }
  }
  if (lcdAddr) {
    lcd = new LiquidCrystal_I2C(lcdAddr, 16, 2);
    lcd->init();
    lcd->backlight();
    lcd->setCursor(0, 0); lcd->print("Charm ready");
    lcd->setCursor(0, 1); lcd->print("LCD at 0x"); lcd->print(lcdAddr, HEX);
  }
  Serial.print("LCD address: "); Serial.println(lcdAddr, HEX);
  beep(80);  // startup beep
}

void loop() {
  bool btn = digitalRead(PIN_BUTTON);
  if (btn != lastBtn) {
    delay(20);
    btn = digitalRead(PIN_BUTTON);
    if (btn != lastBtn) {
      lastBtn = btn;
      if (btn == LOW) {
        presses++;
        Serial.print("Button pressed "); Serial.println(presses);
        if (lcd) { lcd->setCursor(0, 0); lcd->print("Button pressed  "); lcd->setCursor(0, 1); lcd->print("Count: "); lcd->print(presses); lcd->print("        "); }
        beep(60);
      }
    }
  }
  // LED: slow blink = LCD found on I2C, fast blink = no LCD found.
  if (millis() - lastBlink > (lcdAddr ? 500UL : 100UL)) { lastBlink = millis(); digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN)); }
}
