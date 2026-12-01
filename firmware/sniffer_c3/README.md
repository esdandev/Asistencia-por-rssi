# Firmware del ancla ESP32-C3

Sketch de **prueba de concepto** para la semana 1. Escucha las tramas Wi-Fi del
teléfono en modo promiscuo, mide el RSSI y lo manda por UDP a la notebook.

- Archivo: [`sniffer_c3.ino`](sniffer_c3.ino)
- Placa: **ESP32-C3 SuperMini** (ESP32C3 Dev Module)
- Core: Arduino ESP32 (2.x o 3.x; verificar la API del sniffer)
- No requiere librerías externas: usa `WiFi.h`, `WiFiUdp.h` y `esp_wifi.h`.

---

## 1. Qué hace

```
Teléfono (página /a, latido cada 500 ms)
   │ tramas 802.11 de datos
   ▼
ESP32-C3 conectado al AP, canal 2.4 GHz
   │ callback promiscuo: copia MAC (Addr2) + RSSI a una cola
   ▼
loop(): envía UDP a la notebook
   A1,aa:bb:cc:dd:ee:ff,-63,42,123456
```

- `A<id>`: ancla 1, 2 o 3.
- `<mac>`: MAC del teléfono (transmisor).
- `<rssi>`: dBm de la trama.
- `<seq>`: contador, para detectar pérdidas.
- `<millis>`: tiempo del ancla, solo depuración.

El servidor escucha en UDP **5005** (`python sim/servidor.py --real ...`).

---

## 2. Configuración

Editá el bloque de arriba del sketch:

```cpp
#define WIFI_SSID        "Personal-288"             // el SSID real de tu Wi-Fi
#define WIFI_PASS        ""                 // completar con la clave
#define SERVIDOR_IP      "192.168.1.3"      // IP de la PC en la LAN
#define SERVIDOR_PUERTO  5005
#define ANCLA_ID         1                 // 1, 2 o 3
#define MODO_DESCUBRIR   2                 // 0 = una MAC; 1 = listar; 2 = todas
#define MAC_OBJETIVO     "aa:bb:cc:dd:ee:ff"
```

Requisitos de la red:

- AP en **2.4 GHz**, canal fijo, 20 MHz.
- Sin aislamiento de clientes.
- La notebook y el C3 en la misma subred.
- Firewall UDP 5005 abierto.

### Si usás el Wi-Fi del lugar

Cambiá `WIFI_SSID`, `WIFI_PASS` y `SERVIDOR_IP` por los del lugar; reflasheá las
3 anclas. El servidor va con `--ip <IP-LUGAR> --ssid "WIFI-LUGAR"`. Exigencias:

- 2.4 GHz para el mismo SSID (si el teléfono está en 5 GHz, las anclas no lo ven).
- Sin aislamiento de clientes.
- WPA2-PSK; el sketch no implementa WPA2-Enterprise ni portal cautivo.
- Misma LAN/subred y IP estable de la notebook.

Si el AP del lugar no cumple, volvé al hotspot **AULA** o usá un router propio.

---

## 3. Flashear

1. Arduino IDE 2.x → Boards Manager → **esp32** (Espressif).
2. Placa: **ESP32C3 Dev Module**.
3. Herramientas:
   - USB CDC On Boot: **Enabled** (para ver el Serial por USB).
   - Flash size: 4 MB.
   - Partition: default.
4. Abrí `sniffer_c3.ino`, configurá SSID/clave/IP y subí.
5. Monitor Serial a **115200**.

Salida esperada:

```
Ancla 1 · modo DESCUBRIR
Conectando a Personal-288
.......
IP 192.168.137.50 · canal 6 · RSSI AP -45 dBm
Sniffer activo. Abrí la página del alumno para generar tráfico.
```

Si `canal > 14`, el AP está en 5 GHz y el C3 no puede escuchar. Si no conecta,
revisá SSID/clave/banda.

---

## 4. Modo descubrir (`MODO_DESCUBRIR 1`)

Sirve para encontrar la MAC del teléfono.

1. Abrí la página del alumno en el teléfono.
2. Dejá la pantalla encendida y la página en primer plano.
3. En el Serial aparecen las MACs con su RSSI:
   ```
   aa:bb:cc:dd:ee:ff  -52 dBm
   aa:bb:cc:dd:ee:ff  -54 dBm
   ```
4. La MAC del teléfono es la que se repite cada ~500 ms y cambia de RSSI al
   alejarte.

También podés comparar con:

- La lista de clientes del router.
- `arp -a` en la notebook.
- El panel del docente (muestra la MAC resuelta al registrar).

---

## 5. Modo todas (`MODO_DESCUBRIR 2`, el normal)

No hace falta cargar ninguna MAC. El ancla manda una muestra por **cada** MAC
que ve (máximo una cada 500 ms por MAC) y el servidor descarta las que no son
alumnos registrados. El servidor ya sabe la MAC de cada alumno porque la resuelve
con `arp` cuando el alumno confirma en la página.

1. Subí el sketch con `MODO_DESCUBRIR 2`.
2. Arrancá el servidor real:
   ```powershell
   python sim\servidor.py --real --ip 192.168.1.3 --clave demo
   ```
3. Cada alumno abre la página y confirma.
4. El panel muestra `anclas_ok` y el RSSI de cada uno.

Así funcionan las 3 anclas con 5, 30 o 40 alumnos: todas con el mismo firmware,
solo cambia `ANCLA_ID`.

### Modo objetivo (`MODO_DESCUBRIR 0`, opcional)

Para probar un solo teléfono con menos tráfico: poné su MAC en `MAC_OBJETIVO`.
El ancla ignora el resto. Sirve para medir un alumno sin ruido de otros equipos.

El sketch manda como máximo una muestra cada 200 ms (modo 0) o una cada 500 ms
por MAC (modo 2). Si el teléfono no transmite (pantalla apagada, página en
segundo plano), no hay muestras.

---

## 6. Tres anclas

- Flasheá el mismo sketch con `ANCLA_ID` 1, 2 y 3.
- Ubicalas en triángulo, ~1 m de altura, lejos de metal.
- Verificá que las tres reporten el mismo canal.
- Con una o dos anclas, el servidor queda en `DUDOSO`: faltan anclas con muestras.
  Hacen falta las tres para confirmar `DENTRO`.

---

## 7. Problemas

| Síntoma | Causa | Solución |
|---|---|---|
| No conecta al AP | 5 GHz, SSID/clave, AP apagado | Forzar 2.4 GHz; revisar credenciales |
| `canal > 14` | AP en 5 GHz | Configurar 2.4 GHz |
| No aparecen MACs | Página cerrada, pantalla apagada, AP aislado | Primer plano; isolation off |
| No llega UDP | IP/puerto/firewall | `ping`; regla UDP 5005; misma subred |
| MAC equivocada | MAC privada o teléfono distinto | Comparar con ARP/ruter; reflashear |
| El C3 se reinicia | Alimentación/USB | Otro cable/cargador |
| La tasa es baja | AP ocupado, lejos, 5 GHz | Canal; acercar; router mejor |
| El Serial no muestra nada | USB CDC off | Habilitar USB CDC On Boot |

---

## 8. Limitaciones de esta versión

- El modo 2 manda **todas** las MAC vistas; el servidor filtra los alumnos. Con
  mucha gente ajena al aula el tráfico UDP sube (≈2 muestras/s por MAC).
- No implementa la lista dinámica de MACs (`W`) ni el “hola” (`H`).
- No manda un heartbeat de salud del ancla.
- No usa ESP-IDF puro; el callback y la conexión STA deben validarse con el core
  instalado.
- No captura payloads; solo cabecera y RSSI.

### Siguiente versión (semana 2)

1. Al arrancar, mandar `H,<id>` al servidor; el servidor guarda la IP.
2. Escuchar en UDP 5006 un mensaje `W,<mac1>,<mac2>,...`.
3. Reemplazar la lista de MACs (doble buffer o sección crítica).
4. Filtrar en el callback contra la lista.
5. Mandar `A<id>,<mac>,<rssi>,<seq>,<ms>` para cada MAC vigilada.
6. Watchdog: si no hay UDP del servidor en 60 s, seguir sniffando pero avisar por
   Serial.
7. Heartbeat `H` cada 10 s para que el panel sepa que el ancla está viva.

---

## 9. Ética y uso

- Usalo solo en tu red y con consentimiento de los participantes.
- El modo promiscuo ve cabeceras de tramas ajenas; no captures ni publiques
  payloads, SSIDs de terceros ni MACs que no sean parte del ensayo.
- No lo dejes corriendo fuera del aula.
- La MAC es un dato pseudónimo; tratala como dato personal.
- Este sketch es una prueba educativa, no un producto de vigilancia.
