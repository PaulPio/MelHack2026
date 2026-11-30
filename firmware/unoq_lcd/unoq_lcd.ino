// UNO Q status screen: shows what the hub is doing on the LCD1602.
//
// The microcontroller offers an RPC method "lcd(line1, line2)" through Arduino's Bridge.
// hub/lcd_bridge.py (on the hub machine) listens to the hub's /ui events and calls it
// through the UNO Q's arduino-router, forwarded over USB with adb. No Wi-Fi needed.
//
// Wiring (unchanged): LCD GND->GND, VCC->5V, SDA->SDA, SCL->SCL.
#include <Arduino_RouterBridge.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>

LiquidCrystal_I2C *lcd = nullptr;
uint8_t lcdAddr = 0;
String pending1 = "", pending2 = "";
volatile bool dirty = false;
unsigned long lastBlink = 0;

bool found(uint8_t a) { Wire.beginTransmission(a); return Wire.endTransmission() == 0; }

String fit(const String &s) {  // exactly 16 characters so old text is overwritten
  String out = s.substring(0, 16);
  while (out.length() < 16) out += ' ';
  return out;
}

void draw(const String &l1, const String &l2) {
  if (!lcd) return;
  lcd->setCursor(0, 0); lcd->print(fit(l1));
  lcd->setCursor(0, 1); lcd->print(fit(l2));
}

// Called by the hub side. provide_safe runs it from loop(), so I2C is not used concurrently.
bool showText(String l1, String l2) {
  pending1 = l1; pending2 = l2; dirty = true;
  return lcd != nullptr;
}

void setup() {
  pinMode(LED_BUILTIN, OUTPUT);
  Wire.begin();
  for (uint8_t a = 0x20; a <= 0x3F && !lcdAddr; a++) if (found(a)) lcdAddr = a;
  if (lcdAddr) {
    lcd = new LiquidCrystal_I2C(lcdAddr, 16, 2);
    lcd->init();
    lcd->backlight();
    draw("Alfred", "Waiting for hub");
  }
  Bridge.begin();
  Bridge.provide_safe("lcd", showText);
}

void loop() {
  if (dirty) { dirty = false; draw(pending1, pending2); }
  // Heartbeat: slow blink = LCD found, fast blink = no LCD.
  if (millis() - lastBlink > (lcdAddr ? 1000UL : 150UL)) {
    lastBlink = millis();
    digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN));
  }
}
