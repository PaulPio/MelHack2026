// Pocket AI Charm firmware (ESP32, Arduino core 3.x)
//
// Supports both /charm input contracts:
//   - Legacy push-to-talk (always active when button on PIN_BUTTON is held):
//       {"type":"start","rate":16000} -> binary PCM16 mono 16 kHz -> {"type":"end"}
//   - Continuous 16 kHz, 16-bit mono PCM streaming for hub-side "Hey Mel"
//     wake-word detection when CONTINUOUS_MIC is enabled in config.h.
//
// Protocol (WebSocket, ws://HUB_HOST:HUB_PORT/charm):
//   Charm -> hub  text   {"type":"start","rate":16000}   (push-to-talk start)
//   Charm -> hub  binary 16 kHz, 16-bit signed mono PCM chunks
//   Charm -> hub  text   {"type":"end"}                  (push-to-talk end)
//   hub -> Charm  text   {"type":"status","text":"..."}   show on LCD
//   hub -> Charm  text   {"type":"say","text":"..."}      headline; audio follows
//   hub -> Charm  binary 16 kHz, 16-bit signed mono PCM   play on speaker
//   hub -> Charm  text   {"type":"done"}                  end of spoken reply
//   hub -> Charm  text   {"type":"error","text":"..."}    show error + beep
//
// During reply playback (`say`/binary PCM until `done` + DMA settle tail),
// microphone transmission is muted and stale I2S RX frames are drained before
// capture resumes so the hub never hears its own speaker output.
//
// Libraries: WebSockets (Markus Sattler), LiquidCrystal I2C (Frank de Brabander).

#include <WiFi.h>
#include <Wire.h>
#include <ESP_I2S.h>
#include <WebSocketsClient.h>
#include <LiquidCrystal_I2C.h>
#if __has_include("config.h")
#include "config.h"
#else
#include "config.example.h"
#endif

#ifndef CONTINUOUS_MIC
#define CONTINUOUS_MIC 0
#endif

#ifndef SPEAKER_ATTEN_SHIFT
#define SPEAKER_ATTEN_SHIFT 0
#endif

static const uint32_t SAMPLE_RATE = 16000;
static const size_t FRAMES_PER_CHUNK = 512;          // 32 ms per mic WebSocket frame (1024 B)
static const size_t PLAY_QUEUE_SAMPLES = 16384;      // 1.024 s of 16 kHz PCM16 ring buffer (32 KB)
static const size_t PLAY_BATCH_FRAMES = 256;         // 16 ms per non-blocking I2S TX write
static const uint32_t PLAYBACK_TAIL_MS = 140;        // cover 6x240-frame I2S TX DMA tail (~90 ms) + room echo
static const uint32_t PLAYBACK_STALE_MS = 8000;      // safety unmute if "done" is ever lost

I2SClass i2s;
WebSocketsClient ws;
LiquidCrystal_I2C lcd(LCD_ADDR, 16, 2);

bool i2sReady = false;
bool lcdReady = false;
bool hubConnected = false;
bool recording = false;
bool continuousMic = (CONTINUOUS_MIC != 0);
bool playbackActive = false;
bool playbackDonePending = false;
uint32_t lastPlaybackActivityMs = 0;
uint32_t micMuteUntilMs = 0;
bool rxDrainNeeded = false;

bool lastButton = HIGH;
uint32_t lastButtonChange = 0;

int32_t micBuf[FRAMES_PER_CHUNK];
int16_t sendBuf[FRAMES_PER_CHUNK];
int32_t playBuf[PLAY_BATCH_FRAMES];

int16_t playQueue[PLAY_QUEUE_SAMPLES];
size_t playReadIdx = 0;
size_t playWriteIdx = 0;
size_t playQueuedSamples = 0;

// ---------- LCD and buzzer ----------

bool probeI2c(uint8_t addr) {
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

void show(const String &line1, const String &line2 = "") {
  Serial.printf("[LCD] %s | %s\n", line1.c_str(), line2.c_str());
  if (!lcdReady) return;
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
    if (i + 1 < times) delay(ms);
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

// ---------- Audio playback and capture ----------

void clearPlaybackQueue() {
  playReadIdx = 0;
  playWriteIdx = 0;
  playQueuedSamples = 0;
}

void flushI2sSilence() {
  if (!i2sReady) return;
  memset(playBuf, 0, sizeof(playBuf));
  i2s.write((const uint8_t *)playBuf, sizeof(playBuf));
}

void drainMicDma() {
  if (!i2sReady) return;
  // Drain up to ~100 ms of stale DMA RX data captured during speaker playback.
  for (int i = 0; i < 4; i++) {
    size_t avail = i2s.available();
    if (avail == 0) break;
    size_t toRead = avail < sizeof(micBuf) ? avail : sizeof(micBuf);
    toRead &= ~(sizeof(int32_t) - 1);
    if (toRead == 0) break;
    i2s.readBytes((char *)micBuf, toRead);
  }
}

void beginPlaybackMute() {
  playbackActive = true;
  playbackDonePending = false;
  lastPlaybackActivityMs = millis();
  micMuteUntilMs = lastPlaybackActivityMs + PLAYBACK_TAIL_MS;
  rxDrainNeeded = true;
  // If push-to-talk was held when a spoken reply started, close the turn cleanly.
  if (recording) {
    recording = false;
    if (hubConnected) ws.sendTXT("{\"type\":\"end\"}");
  }
}

void finishPlaybackMute() {
  playbackActive = false;
  playbackDonePending = false;
  micMuteUntilMs = millis() + PLAYBACK_TAIL_MS;
  rxDrainNeeded = true;
  flushI2sSilence();
}

bool isMicMuted() {
  uint32_t now = millis();
  if (playbackActive) {
    if (now - lastPlaybackActivityMs > PLAYBACK_STALE_MS) {
      finishPlaybackMute();
    } else {
      return true;
    }
  }
  if ((int32_t)(now - micMuteUntilMs) < 0) {
    return true;
  }
  if (rxDrainNeeded) {
    drainMicDma();
    rxDrainNeeded = false;
  }
  return false;
}

void writePcmBatchToI2s(const int16_t *samples, size_t count) {
  if (!i2sReady || count == 0) return;
  while (count > 0) {
    size_t n = count < PLAY_BATCH_FRAMES ? count : PLAY_BATCH_FRAMES;
    for (size_t i = 0; i < n; i++) {
      int16_t s = samples[i] >> SPEAKER_ATTEN_SHIFT;
      playBuf[i] = ((int32_t)s) << 16;
    }
    i2s.write((const uint8_t *)playBuf, n * sizeof(int32_t));
    samples += n;
    count -= n;
  }
}

void enqueuePcm16(const uint8_t *data, size_t len) {
  if (!i2sReady || len < sizeof(int16_t)) return;
  beginPlaybackMute();

  const int16_t *samples = (const int16_t *)data;
  size_t count = len / sizeof(int16_t);
  for (size_t i = 0; i < count; i++) {
    if (playQueuedSamples >= PLAY_QUEUE_SAMPLES) {
      // Ring buffer full: flush one batch directly to I2S so incoming frames aren't dropped.
      int16_t overflowBatch[PLAY_BATCH_FRAMES];
      size_t flushCount = playQueuedSamples < PLAY_BATCH_FRAMES ? playQueuedSamples : PLAY_BATCH_FRAMES;
      for (size_t j = 0; j < flushCount; j++) {
        overflowBatch[j] = playQueue[playReadIdx];
        playReadIdx = (playReadIdx + 1) % PLAY_QUEUE_SAMPLES;
      }
      playQueuedSamples -= flushCount;
      writePcmBatchToI2s(overflowBatch, flushCount);
    }
    playQueue[playWriteIdx] = samples[i];
    playWriteIdx = (playWriteIdx + 1) % PLAY_QUEUE_SAMPLES;
    playQueuedSamples++;
  }
}

void servicePlayback() {
  if (playQueuedSamples > 0) {
    int16_t batch[PLAY_BATCH_FRAMES];
    size_t n = playQueuedSamples < PLAY_BATCH_FRAMES ? playQueuedSamples : PLAY_BATCH_FRAMES;
    for (size_t i = 0; i < n; i++) {
      batch[i] = playQueue[playReadIdx];
      playReadIdx = (playReadIdx + 1) % PLAY_QUEUE_SAMPLES;
    }
    playQueuedSamples -= n;
    writePcmBatchToI2s(batch, n);
    lastPlaybackActivityMs = millis();
    micMuteUntilMs = lastPlaybackActivityMs + PLAYBACK_TAIL_MS;
    return;
  }

  if (playbackDonePending) {
    finishPlaybackMute();
  }
}

void streamMicChunk() {
  if (!i2sReady || !hubConnected || isMicMuted()) return;

  size_t got = i2s.readBytes((char *)micBuf, sizeof(micBuf));
  size_t frames = got / sizeof(int32_t);
  for (size_t i = 0; i < frames; i++) {
    int32_t s = micBuf[i] >> MIC_SHIFT;  // INMP441 gives 24-bit data in a 32-bit slot
    if (s > 32767) s = 32767;
    if (s < -32768) s = -32768;
    sendBuf[i] = (int16_t)s;
  }
  if (frames > 0) {
    ws.sendBIN((uint8_t *)sendBuf, frames * sizeof(int16_t));
  }
}

// ---------- WebSocket ----------

void onWsEvent(WStype_t type, uint8_t *payload, size_t length) {
  switch (type) {
    case WStype_CONNECTED:
      hubConnected = true;
      recording = false;
      clearPlaybackQueue();
      playbackActive = false;
      playbackDonePending = false;
      show("Ready", continuousMic ? "Say Hey Mel" : "Hold to talk");
      beep(1, 40);
      break;
    case WStype_DISCONNECTED:
      hubConnected = false;
      recording = false;
      clearPlaybackQueue();
      if (playbackActive) finishPlaybackMute();
      show("No hub", HUB_HOST);
      break;
    case WStype_TEXT: {
      String msg((char *)payload, length);
      String kind = jsonField(msg, "type");
      if (kind == "status") {
        showWrapped(jsonField(msg, "text"));
      } else if (kind == "say") {
        beginPlaybackMute();
        showWrapped(jsonField(msg, "text"));
      } else if (kind == "done") {
        if (playQueuedSamples == 0) {
          finishPlaybackMute();
        } else {
          playbackDonePending = true;
        }
        // Leave the headline on screen; next interaction updates it.
      } else if (kind == "error") {
        clearPlaybackQueue();
        if (playbackActive) finishPlaybackMute();
        showWrapped("Error: " + jsonField(msg, "text"));
        beep(3);
      }
      break;
    }
    case WStype_BIN:
      enqueuePcm16(payload, length);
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
  lcdReady = probeI2c(LCD_ADDR);
  if (lcdReady) {
    lcd.init();
    lcd.backlight();
  } else {
    Serial.printf("LCD not found at 0x%02X (continuing headless)\n", LCD_ADDR);
  }
  show("Charm", "Starting...");

  // One I2S port, full duplex: mic and amp share BCLK and WS.
  i2s.setPins(PIN_I2S_BCK, PIN_I2S_WS, PIN_AMP_DIN, PIN_MIC_SD);
  i2s.setTimeout(40);
  i2sReady = i2s.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT);
  if (!i2sReady) {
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
  servicePlayback();

  bool button = digitalRead(PIN_BUTTON);
  uint32_t now = millis();
  if (button != lastButton && now - lastButtonChange > 30) {  // debounce
    lastButtonChange = now;
    lastButton = button;

    if (button == LOW && hubConnected && !recording && !isMicMuted()) {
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

  if (recording || (continuousMic && hubConnected && !isMicMuted())) {
    streamMicChunk();
  }
}
