void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println();
  Serial.println("SERIAL OK - ESP32-C3");
}

void loop() {
  Serial.println("hola");
  delay(1000);
}
