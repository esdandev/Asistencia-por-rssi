/*
 * sniffer_c3.ino â€” prueba de concepto de un ancla ESP32-C3 SuperMini.
 *
 * Escucha las tramas Wi-Fi 802.11 del telÃ©fono (modo promiscuo), mide el RSSI
 * y manda una lÃ­nea UDP al servidor:
 *
 *     A<ancla>,<mac>,<rssi>,<seq>,<millis>
 *     A1,aa:bb:cc:dd:ee:ff,-63,42,123456
 *
 * Modos:
 *   MODO_DESCUBRIR 1 -> imprime por Serial las MAC que ve (para encontrar la MAC
 *                       del telÃ©fono en el panel del docente).
 *   MODO_DESCUBRIR 0 -> filtra MAC_OBJETIVO y manda UDP (un solo alumno).
 *   MODO_DESCUBRIR 2 -> manda UDP para TODAS las MAC vistas; el servidor ignora
 *                       las que no son alumnos registrados. Sirve para varios
 *                       alumnos a la vez (no hay que cargar MAC a mano).
 *
 * Requisitos:
 *   - El AP debe ser 2.4 GHz, canal fijo, 20 MHz y sin aislamiento de clientes.
 *     Para la prueba, el AP es el punto de acceso "TFI-COMUNICACION".
 *   - El telÃ©fono debe estar cargando la pÃ¡gina /a (hace latidos cada 500 ms).
 *   - El ESP32-C3 se conecta al mismo AP y escucha su mismo canal.
 *
 * Esta versiÃ³n es para la prueba de la semana 1. En producciÃ³n la lista de MACs
 * se recibe por UDP desde el servidor (ver docs/01-arquitectura.md).
 */
#include <WiFi.h>
#include <WiFiUdp.h>
#include <esp_wifi.h>

// ------------------------- ConfiguraciÃ³n -------------------------
#define WIFI_SSID        "TFI-COMUNICACION"         // SSID del WiFi
#define WIFI_PASS        "asistencia2026"             // clave del WiFi

#define SERVIDOR_IP      "192.168.1.200"    // IP fija de la notebook (servidor)
#define SERVIDOR_PUERTO  5005
#define ANCLA_ID         3                 // 1, 2 o 3
#define MODO_DESCUBRIR   2                 // 0 = una MAC; 1 = listar; 2 = todas
#define MAC_OBJETIVO     "aa:bb:cc:dd:ee:ff"
#define INTERVALO_ENVIO_MS 200
#define INTERVALO_TODAS_MS 500             // por MAC, en modo 2

// -----------------------------------------------------------------
WiFiUDP udp;
IPAddress servidor;
QueueHandle_t cola;
uint8_t macObjetivo[6];
uint32_t seq = 0;
uint32_t ultimoEnvio = 0;
int8_t ultimoRssi = 0;
bool hayMuestra = false;
volatile uint32_t descartados = 0;

struct Evento {
  uint8_t mac[6];
  int8_t rssi;
};

struct Visto {
  uint8_t mac[6];
  uint32_t ultimo;
};

Visto vistos[64];
int nVistos = 0;

// Imprime el motivo de cada desconexiÃ³n: 15 = clave/handshake, 2 = auth expire,
// 201 = AP no encontrado, 205 = conexiÃ³n fallida (el AP rechaza al cliente).
void onWifiEvent(arduino_event_id_t evento, arduino_event_info_t info) {
  if (evento == ARDUINO_EVENT_WIFI_STA_DISCONNECTED) {
    Serial.printf("[wifi] desconectado Â· motivo %d\n", info.wifi_sta_disconnected.reason);
  }
}

void parsearMac(const char *texto, uint8_t *salida) {
  unsigned int v[6];
  if (sscanf(texto, "%x:%x:%x:%x:%x:%x", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5]) == 6) {
    for (int i = 0; i < 6; i++) salida[i] = (uint8_t)v[i];
  }
}

void macAString(const uint8_t *mac, char *salida, size_t n) {
  snprintf(salida, n, "%02x:%02x:%02x:%02x:%02x:%02x",
           mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
}

// Se ejecuta en la tarea del driver Wi-Fi: solo copiar a la cola.
void sniffer_cb(void *buf, wifi_promiscuous_pkt_type_t tipo) {
  if (tipo != WIFI_PKT_DATA) return;
  const wifi_promiscuous_pkt_t *pkt = (const wifi_promiscuous_pkt_t *)buf;
  if (pkt->rx_ctrl.sig_len < 24) return;
  const uint8_t *p = pkt->payload;
  Evento ev;
  memcpy(ev.mac, p + 10, 6);   // addr2 = transmisor
  ev.rssi = pkt->rx_ctrl.rssi;
  if (xQueueSend(cola, &ev, 0) != pdTRUE) descartados++;
}

void imprimirDescubrir(const Evento &ev) {
  uint32_t ahora = millis();
  for (int i = 0; i < nVistos; i++) {
    if (memcmp(vistos[i].mac, ev.mac, 6) == 0) {
      if (ahora - vistos[i].ultimo > 1000) {
        vistos[i].ultimo = ahora;
        char mac[18];
        macAString(ev.mac, mac, sizeof(mac));
        Serial.printf("%s  %d dBm\n", mac, ev.rssi);
      }
      return;
    }
  }
  if (nVistos < 64) {
    memcpy(vistos[nVistos].mac, ev.mac, 6);
    vistos[nVistos].ultimo = ahora;
    nVistos++;
    char mac[18];
    macAString(ev.mac, mac, sizeof(mac));
    Serial.printf("%s  %d dBm\n", mac, ev.rssi);
  }
}

void enviarMuestra(const uint8_t *mac, int8_t rssi) {
  char txt[18];
  macAString(mac, txt, sizeof(txt));
  char linea[96];
  int n = snprintf(linea, sizeof(linea), "A%d,%s,%d,%lu,%lu",
                   ANCLA_ID, txt, rssi, (unsigned long)seq++, (unsigned long)millis());
  udp.beginPacket(servidor, SERVIDOR_PUERTO);
  udp.write((const uint8_t *)linea, n);
  udp.endPacket();
}

// Modo 2: manda cada MAC vista como mÃ¡ximo cada INTERVALO_TODAS_MS.
// Si la tabla se llena, reemplaza la MAC que hace mÃ¡s tiempo no se ve.
void enviarTodas(const Evento &ev) {
  uint32_t ahora = millis();
  int libre = -1;
  for (int i = 0; i < nVistos; i++) {
    if (memcmp(vistos[i].mac, ev.mac, 6) == 0) {
      if (ahora - vistos[i].ultimo >= INTERVALO_TODAS_MS) {
        vistos[i].ultimo = ahora;
        enviarMuestra(ev.mac, ev.rssi);
      }
      return;
    }
  }
  if (nVistos < 64) {
    libre = nVistos++;
  } else {
    libre = 0;
    for (int i = 1; i < nVistos; i++)
      if (vistos[i].ultimo < vistos[libre].ultimo) libre = i;
  }
  memcpy(vistos[libre].mac, ev.mac, 6);
  vistos[libre].ultimo = ahora;
  enviarMuestra(ev.mac, ev.rssi);
}

uint8_t bssidObjetivo[6];
int canalObjetivo = 0;

// Apaga la radio, escanea y guarda el BSSID mÃ¡s fuerte del SSID configurado.
// Si el router publica varios nodos con el mismo nombre, esto evita elegir uno
// lejano (causa tÃ­pica de reason=2 "auth expire").
bool buscarBssid() {
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
  delay(2000);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  delay(500);
  int n = WiFi.scanNetworks();
  int mejor = -1;
  for (int i = 0; i < n; i++) {
    if (WiFi.SSID(i) == WIFI_SSID && (mejor < 0 || WiFi.RSSI(i) > WiFi.RSSI(mejor))) mejor = i;
  }
  if (mejor < 0) {
    Serial.println("No veo el SSID en el escaneo. Redes visibles:");
    for (int i = 0; i < n; i++)
      Serial.printf("  %s (%d dBm)\n", WiFi.SSID(i).c_str(), WiFi.RSSI(i));
    return false;
  }
  canalObjetivo = WiFi.channel(mejor);
  memcpy(bssidObjetivo, WiFi.BSSID(mejor), 6);
  Serial.printf("AP %s Â· canal %d Â· BSSID %s Â· %d dBm Â· seguridad %d\n",
                WIFI_SSID, canalObjetivo, WiFi.BSSIDstr(mejor).c_str(), WiFi.RSSI(mejor),
                (int)WiFi.encryptionType(mejor));
  return true;
}

bool esperar(int segundos) {
  uint32_t t = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t < (uint32_t)segundos * 1000) {
    delay(250);
    Serial.print('.');
  }
  return WiFi.status() == WL_CONNECTED;
}

bool conectar() {
  for (int i = 0; i < 3; i++) {
    Serial.print("Conectando a ");
    Serial.println(WIFI_SSID);
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    if (esperar(8)) return true;
    Serial.printf(" (estado %d)\n", WiFi.status());
    if (buscarBssid()) {
      WiFi.begin(WIFI_SSID, WIFI_PASS, canalObjetivo, bssidObjetivo);
      if (esperar(8)) return true;
      Serial.printf(" (estado %d)\n", WiFi.status());
    }
    delay(2000);
  }
  return false;
}

void setup() {
  Serial.begin(115200);
  delay(1200);
  Serial.println();
  Serial.printf("Ancla %d Â· modo %s\n", ANCLA_ID,
                MODO_DESCUBRIR == 0 ? "OBJETIVO" :
                MODO_DESCUBRIR == 2 ? "TODAS" : "DESCUBRIR");
  parsearMac(MAC_OBJETIVO, macObjetivo);
  if (!servidor.fromString(SERVIDOR_IP)) {
    Serial.println("ERROR: SERVIDOR_IP no es una IP vÃ¡lida.");
  }

  cola = xQueueCreate(64, sizeof(Evento));

  WiFi.onEvent(onWifiEvent);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  // Si no conecta, NO reiniciar: un reinicio hace desaparecer el COM USB y
  // parece que la placa se desconecta. Reintentamos y dejamos el puerto vivo.
  while (!conectar()) {
    Serial.println();
    Serial.println("ERROR: no conecta al Wi-Fi. Reintentando en 15 s...");
    delay(15000);
  }

  int canal = WiFi.channel();
  Serial.printf("IP %s Â· canal %d Â· RSSI AP %d dBm\n",
                WiFi.localIP().toString().c_str(), canal, WiFi.RSSI());
  if (canal > 14) {
    Serial.println("ERROR: el AP estÃ¡ en 5 GHz; el ESP32-C3 solo ve 2.4 GHz.");
    Serial.println("CambiÃ¡ el hotspot a 2.4 GHz y reiniciÃ¡ la placa.");
    return;  // no reiniciar: el puerto USB queda vivo para ver el error
  }

  wifi_promiscuous_filter_t filtro;
  filtro.filter_mask = WIFI_PROMIS_FILTER_MASK_DATA;
  esp_wifi_set_promiscuous_filter(&filtro);
  esp_wifi_set_promiscuous_rx_cb(sniffer_cb);
  esp_wifi_set_promiscuous(true);

  udp.begin(0);
  Serial.println("Sniffer activo. AbrÃ­ la pÃ¡gina del alumno para generar trÃ¡fico.");
}

void loop() {
  Evento ev;
  while (xQueueReceive(cola, &ev, 0) == pdTRUE) {
    if (MODO_DESCUBRIR == 1) {
      imprimirDescubrir(ev);
    } else if (MODO_DESCUBRIR == 2) {
      enviarTodas(ev);
    } else if (memcmp(ev.mac, macObjetivo, 6) == 0) {
      ultimoRssi = ev.rssi;
      hayMuestra = true;
    }
  }

  if (MODO_DESCUBRIR == 0 && hayMuestra && millis() - ultimoEnvio >= INTERVALO_ENVIO_MS) {
    enviarMuestra(macObjetivo, ultimoRssi);
    hayMuestra = false;
    ultimoEnvio = millis();
  }

  static uint32_t ultimoReporte = 0;
  if (millis() - ultimoReporte > 10000) {
    ultimoReporte = millis();
    Serial.printf("[ancla %d] descartados por cola: %lu\n",
                  ANCLA_ID, (unsigned long)descartados);
  }
}
