// Lists the Wi-Fi networks the ESP32 can see (2.4 GHz only), every 5 s.
#include <WiFi.h>
void setup() { Serial.begin(115200); WiFi.mode(WIFI_STA); WiFi.disconnect(); delay(100); }
void loop() {
  int n = WiFi.scanNetworks();
  Serial.printf("SCAN %d networks\n", n);
  for (int i = 0; i < n; i++)
    Serial.printf("  [%s] ch%d %ddBm\n", WiFi.SSID(i).c_str(), WiFi.channel(i), WiFi.RSSI(i));
  delay(5000);
}
