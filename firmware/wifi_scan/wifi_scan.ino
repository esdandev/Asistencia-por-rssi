/*
 * wifi_scan.ino — escáner de Wi-Fi 2.4 GHz para el ESP32-C3.
 *
 * Sirve para descubrir el SSID real y el canal del router cuando la PC no
 * tiene adaptador Wi-Fi. No se conecta a ninguna red: solo escucha beacons.
 *
 * Abrir el Serial Monitor a 115200. Repite el escaneo cada 10 s.
 */
#include <WiFi.h>

void setup() {
  Serial.begin(115200);
  delay(1500);
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  delay(200);
  Serial.println();
  Serial.println("ESCANEO 2.4 GHz - ESP32-C3");
  Serial.println("(las redes de 5 GHz no aparecen: el C3 no las ve)");
}

void loop() {
  int n = WiFi.scanNetworks();
  Serial.printf("\nRedes encontradas: %d\n", n);
  Serial.println("  #  SSID                              RSSI   canal  seguridad");
  for (int i = 0; i < n; i++) {
    String ssid = WiFi.SSID(i);
    if (ssid.length() == 0) ssid = "(oculta)";
    Serial.printf("%3d  %-32s  %4d  %5d  %s\n",
                  i + 1,
                  ssid.c_str(),
                  WiFi.RSSI(i),
                  WiFi.channel(i),
                  WiFi.encryptionType(i) == WIFI_AUTH_OPEN ? "abierta" : "con clave");
  }
  Serial.println("----------------------------------------------------------------");
  Serial.println("Buscá la red de tu router (RSSI más fuerte). Anotá el SSID exacto.");
  delay(10000);
}
