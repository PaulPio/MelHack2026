// Pocket AI Charm firmware (ESP32, Arduino core 3.x)
//
// Hold the button to talk: mic audio streams to the hub as 16 kHz, 16-bit mono PCM.
// Release: the hub answers with status text and 16 kHz, 16-bit mono PCM to play.
//
// Protocol (WebSocket, ws://HUB_HOST:HUB_PORT/charm):
//   Charm -> hub  text   {"type":"start","rate":16000}
//   Charm -> hub  binary PCM chunks while the button is held
//   Charm -> hub  text   {"type":"end"}
//   hub -> Charm  text   {"type":"status","text":"..."}   show on LCD
//   hub -> Charm  text   {"type":"say","text":"..."}      headline; audio follows
//   hub -> Charm  binary PCM chunks                       play on speaker
//   hub -> Charm  text   {"type":"done"}
//   hub -> Charm  text   {"type":"error","text":"..."}
//
// Libraries: WebSockets (Markus Sattler), LiquidCrystal I2C (Frank de Brabander).

#include <WiFi.h>
#include <Wire.h>
#include <ESP_I2S.h>
#include <WebSocketsClient.h>
#include <LiquidCrystal_I2C.h>
#include "config.h"

static const uint32_t SAMPLE_RATE = 16000;
static const size_t FRAMES_PER_CHUNK = 512;  // 32 ms of audio per WebSocket message

I2SClass i2s;
WebSocketsClient ws;
LiquidCrystal_I2C lcd(LCD_ADDR, 16, 2);

bool hubConnected = false;
bool recording = false;
bool lastButton = HIGH;
uint32_t lastButtonChange = 0;

int32_t micBuf[FRAMES_PER_CHUNK];
int16_t sendBuf[FRAMES_PER_CHUNK];
int32_t playBuf[FRAMES_PER_CHUNK];

// ---------- LCD and buzzer ----------

void show(const String &line1, const String &line2 = "") {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(line1.substring(0, 16));
  lcd.setCursor(0, 1);
  lcd.print(line2.substring(0, 16));
}

// Show up to 32 characters across both lines.
void showWrapped(const String &text) {
  show(text.substring(0, 16), text.length() > 16 ? text.substring(16, 32) : "");
}

void beep(int times, int ms = 80) {
  for (int i = 0; i < times; i++) {
    digitalWrite(PIN_BUZZER, HIGH);
    delay(ms);
    digitalWrite(PIN_BUZZER, LOW);
    delay(ms);
  }
}

// ---------- Tiny JSON helpers (the hub sends flat objects only) ----------

String jsonField(const String &json, const String &key) {
  String pat = "\"" + key + "\":\"";
  int start = json.indexOf(pat);
  if (start < 0) return "";
  start += pat.length();
  String out;
  for (int i = start; i < (int)json.length(); i++) {
    char c = json[i];
    if (c == '\\' && i + 1 < (int)json.length()) { out += json[++i]; continue; }
    if (c == '"') break;
    out += c;
  }
  return out;
}

// ---------- Audio ----------

void playPcm16(const uint8_t *data, size_t len) {
  // Hub sends 16-bit mono samples; the I2S bus runs 32-bit slots.
  const int16_t *samples = (const int16_t *)data;
  size_t count = len / 2;
  while (count > 0) {
    size_t n = count < FRAMES_PER_CHUNK ? count : FRAMES_PER_CHUNK;
    for (size_t i = 0; i < n; i++) playBuf[i] = ((int32_t)samples[i]) << 16;
    i2s.write((const uint8_t *)playBuf, n * sizeof(int32_t));
    samples += n;
    count -= n;
  }
}

void streamMicChunk() {
  size_t got = i2s.readBytes((char *)micBuf, sizeof(micBuf));
  size_t frames = got / sizeof(int32_t);
  for (size_t i = 0; i < frames; i++) {
    int32_t s = micBuf[i] >> MIC_SHIFT;  // INMP441 gives 24-bit data in a 32-bit slot
    if (s > 32767) s = 32767;
    if (s < -32768) s = -32768;
    sendBuf[i] = (int16_t)s;
  }
  if (frames) ws.sendBIN((uint8_t *)sendBuf, frames * sizeof(int16_t));
}

// ---------- WebSocket ----------

void onWsEvent(WStype_t type, uint8_t *payload, size_t length) {
  switch (type) {
    case WStype_CONNECTED:
      hubConnected = true;
      show("Ready", "Hold to talk");
      beep(1, 40);
      break;
    case WStype_DISCONNECTED:
      hubConnected = false;
      show("No hub", HUB_HOST);
      break;
    case WStype_TEXT: {
      String msg((char *)payload, length);
      String kind = jsonField(msg, "type");
      if (kind == "status" || kind == "say") {
        showWrapped(jsonField(msg, "text"));
      } else if (kind == "done") {
        // Leave the headline on screen; next press clears it.
      } else if (kind == "error") {
        showWrapped("Error: " + jsonField(msg, "text"));
        beep(3);
      }
      break;
    }
    case WStype_BIN:
      playPcm16(payload, length);
      break;
    default:
      break;
  }
}

// ---------- Setup and loop ----------

void setup() {
  Serial.begin(115200);
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);

  Wire.begin(PIN_SDA, PIN_SCL);
  lcd.init();
  lcd.backlight();
  show("Charm", "Starting...");

  // One I2S port, full duplex: mic and amp share BCLK and WS.
  i2s.setPins(PIN_I2S_BCK, PIN_I2S_WS, PIN_AMP_DIN, PIN_MIC_SD);
  if (!i2s.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    Serial.println("I2S init failed");
    show("I2S failed", "Check wiring");
    beep(5);
  }

  show("Wi-Fi...", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  uint32_t wifiStart = millis();
  while (WiFi.status() != WL_CONNECTED) {
    delay(250);
    Serial.print(".");
    if (millis() - wifiStart > 15000) {  // retry, and say why it is not connecting
      wl_status_t st = WiFi.status();
      Serial.printf("\nWi-Fi status %d (%s), retrying\n", st,
                    st == WL_NO_SSID_AVAIL ? "network not found" :
                    st == WL_CONNECT_FAILED ? "wrong password?" : "still trying");
      show("Wi-Fi retry", st == WL_CONNECT_FAILED ? "Check password" : WIFI_SSID);
      WiFi.disconnect();
      WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
      wifiStart = millis();
    }
  }
  Serial.printf("\nWi-Fi OK, IP %s\n", WiFi.localIP().toString().c_str());
  show("Hub...", HUB_HOST);

  ws.begin(HUB_HOST, HUB_PORT, HUB_PATH);
  ws.onEvent(onWsEvent);
  ws.setReconnectInterval(2000);
  ws.enableHeartbeat(15000, 3000, 2);
}

void loop() {
  ws.loop();

  bool button = digitalRead(PIN_BUTTON);
  uint32_t now = millis();
  if (button != lastButton && now - lastButtonChange > 30) {  // debounce
    lastButtonChange = now;
    lastButton = button;

    if (button == LOW && hubConnected && !recording) {
      recording = true;
      ws.sendTXT("{\"type\":\"start\",\"rate\":16000}");
      show("Listening...", "");
    } else if (button == HIGH && recording) {
      recording = false;
      ws.sendTXT("{\"type\":\"end\"}");
      show("Thinking...", "");
    } else if (button == LOW && !hubConnected) {
      beep(2);
    }
  }

  if (recording) streamMicChunk();
}
