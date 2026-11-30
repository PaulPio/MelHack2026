// UNO Q upload test: blink the built-in LED fast for 5 s, then slow.
void setup() { pinMode(LED_BUILTIN, OUTPUT); }
void loop() {
  int ms = millis() < 5000 ? 100 : 500;
  digitalWrite(LED_BUILTIN, HIGH); delay(ms);
  digitalWrite(LED_BUILTIN, LOW);  delay(ms);
}
