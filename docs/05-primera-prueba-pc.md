# 05 · Primera prueba real: Wi-Fi actual + 3 ESP32-C3

> Configuración para esta PC: **Ethernet 192.168.1.3**, router en
> **192.168.1.1**, Wi-Fi de la casa en **2.4 GHz** (SSID `Personal-288`), 3 ESP32-C3 y
> Tailscale Funnel para ver el panel desde afuera.

**Esta PC no tiene adaptador Wi-Fi**: `Get-NetAdapter` solo muestra Ethernet y
Tailscale. Por eso el servidor va por **Ethernet 192.168.1.3** y las 3 anclas y
el teléfono se conectan al **Wi-Fi del router**. No necesitás hotspot en la PC.

---

## 0. Esquema

```
Teléfono ──Wi-Fi 2.4 "Personal-288"──┐
ESP32-C3 1 ─Wi-Fi 2.4 "Personal-288"─┤
ESP32-C3 2 ─Wi-Fi 2.4 "Personal-288"─┼── Router 192.168.1.1
ESP32-C3 3 ─Wi-Fi 2.4 "Personal-288"─┘        │
                                      ├── Ethernet ── PC 192.168.1.3 (servidor)
                                      └── Internet ── Tailscale Funnel
```

La PC no escucha Wi-Fi: solo corre el servidor y recibe UDP de las anclas. Las
que tienen que estar en **2.4 GHz** son las 3 anclas y el teléfono.

### Requisitos

| Requisito | Cómo verificarlo |
|---|---|
| SSID del Wi-Fi | En el teléfono o en la etiqueta del router. En el sketch está `Personal-288`; si tu red se llama distinto, cambialo. |
| 2.4 GHz | El teléfono y las anclas en la misma banda/SSID. Si el teléfono está en 5 GHz, no funciona. |
| Misma LAN | PC 192.168.1.3, teléfono 192.168.1.x, anclas 192.168.1.x. |
| Sin aislamiento | El teléfono tiene que abrir `http://192.168.1.3:8080/salud`; las anclas mandar UDP 5005. |
| WPA2-PSK | El sketch no hace eduroam/WPA2-Enterprise ni portal cautivo. |
| IP estable | La PC en 192.168.1.3; si cambia, cambiá el QR y `SERVIDOR_IP`. |

> **SSID y clave:** en el sketch ya están `WIFI_SSID "Personal-288"` y la clave
> real. El ejemplo de abajo muestra la clave vacía por seguridad; no publiques
> el sketch con la clave en un repo. Si el SSID real no es `Personal-288`,
> cambialo también. La PC no puede leerlo porque no tiene adaptador Wi-Fi.

---

## 1. Instalar Arduino IDE y el core ESP32

1. Descargá **Arduino IDE 2.x** desde <https://www.arduino.cc/en/software> e
   instalalo.
2. **File → Preferences → Additional Boards Manager URLs**:
   ```
   https://espressif.github.io/arduino-esp32/package_esp32_index.json
   ```
3. **Tools → Board → Boards Manager** → buscá **esp32** → instalá
   **esp32 by Espressif Systems**.
4. Cerrá y abrí el IDE.

### Placa y puerto

Con el C3 conectado:

- **Tools → Board:** `ESP32C3 Dev Module`
- **Tools → USB CDC On Boot:** `Enabled`
- **Tools → Flash Size:** `4MB`
- **Tools → Upload Speed:** `921600` (si falla, `115200`)
- **Tools → Port:** el COM que aparezca.

Si no aparece el COM: cable USB-C **de datos**, otro puerto USB, o driver
**CH340/CP210x** según la placa. Si falla la carga: **BOOT + RESET** (mantené
BOOT, tocá RESET, soltá BOOT) y subí de nuevo.

---

## 2. Abrir el sketch y configurar el primer C3

Abrí:

```
C:\Users\danie\Desktop\Daniel\Projects\Comunicacion\firmware\sniffer_c3\sniffer_c3.ino
```

### Si no sabés el SSID: escáner de Wi-Fi

Como esta PC no tiene adaptador Wi-Fi, el ESP32-C3 puede escanear las redes
2.4 GHz por vos. Abrí y subí:

```
C:\Users\danie\Desktop\Daniel\Projects\Comunicacion\firmware\wifi_scan\wifi_scan.ino
```

Abrí el Serial Monitor a 115200 y **apretá RESET** en la placa (o desenchufá y
volvé a enchufar el USB). Deberías ver:

```
ESCANEO 2.4 GHz - ESP32-C3
Redes encontradas: N
  #  SSID                              RSSI   canal  seguridad
  1  TuRed                              -38      6  con clave
  ...
```

Buscá la red con **RSSI más fuerte** (la del router) y anotá el **SSID exacto** y
el **canal**. Las redes de 5 GHz no aparecen: el C3 no las ve. Después volvé al
sketch `sniffer_c3.ino` y poné ese SSID.

Configuración para el **primer C3**:

```cpp
#define WIFI_SSID        "Personal-288"             // SSID real de tu Wi-Fi
#define WIFI_PASS        ""                 // COMPLETAR con la clave
#define SERVIDOR_IP      "192.168.1.3"      // IP de esta PC (Ethernet)
#define SERVIDOR_PUERTO  5005
#define ANCLA_ID         1
#define MODO_DESCUBRIR   2                  // 2 = todas las MAC (varios alumnos)
#define MAC_OBJETIVO     "aa:bb:cc:dd:ee:ff"
```

1. Completá `WIFI_PASS`.
2. Verificá `WIFI_SSID` (si tu red no se llama `Personal-288`, cambialo).
3. Subí el sketch.
4. Abrí **Tools → Serial Monitor** a **115200**.

Deberías ver:

```
Ancla 1 · modo DESCUBRIR
Conectando a Personal-288
.......
IP 192.168.1.50 · canal 6 · RSSI AP -45 dBm
Sniffer activo. Abrí la página del alumno para generar tráfico.
```

Si ves `ERROR: no conecta al Wi-Fi` o `Reintentando en 10 s...`, el sketch
está vivo, pero no conecta: revisá SSID/clave, que el Wi-Fi sea 2.4 GHz y que el
router no sea eduroam/portal. El sketch ya no reinicia; mantiene el COM vivo.

El sketch también imprime `Estado Wi-Fi: N` y una lista de las redes **2.4 GHz**
visibles. Si `Personal-288` no aparece en esa lista, es una red de 5 GHz o está
fuera de alcance: usá el SSID de 2.4 GHz del router. Si aparece con `WPA3`, probá
poner el router en WPA2/WPA3 mixto o WPA2.

Si ves `Redes visibles: -2`, el escaneo **falló** (no significa “0 redes”):
la radio quedó en estado “connecting”. El sketch actual apaga y enciende la
radio antes de escanear. Si después de eso sigue en `-2`, probá otro ESP32-C3:
puede ser un problema de la placa/driver.

Si `canal > 14`, el AP está en 5 GHz: usá el SSID de 2.4 GHz.

---

## 3. Firewall y servidor

### Firewall

En PowerShell **como administrador**:

```powershell
New-NetFirewallRule -DisplayName "Asistencia TCP 8080" -Direction Inbound `
  -Protocol TCP -LocalPort 8080 -Action Allow -Profile Any

New-NetFirewallRule -DisplayName "Asistencia UDP 5005" -Direction Inbound `
  -Protocol UDP -LocalPort 5005 -Action Allow -Profile Any
```

La red de Ethernet figura como “Pública”; por eso `-Profile Any` en la prueba.

### Servidor

```powershell
cd C:\Users\danie\Desktop\Daniel\Projects\Comunicacion
python sim\presencia.py
python sim\servidor.py --real --ip 192.168.1.3 --ssid "Personal-288" --clave demo
```

Salida esperada:

```
Panel docente : http://192.168.1.3:8080/?clave=demo
Página alumno : http://192.168.1.3:8080/a?t=...
QR            : http://192.168.1.3:8080/qr.png
Anclas UDP    : 0.0.0.0:5005
Modo          : REAL (UDP)
SSID (UI)     : Personal-288
```

Abrí el panel:

```
http://192.168.1.3:8080/?clave=demo
```

---

## 4. Registrar el teléfono (la MAC se resuelve sola)

1. Teléfono conectado al Wi-Fi **2.4 GHz** (`Personal-288` o el SSID real).
2. Escaneá el QR del panel o abrí la URL “Página alumno”.
3. Elegí un nombre y confirmá.
4. Dejá la página abierta y la pantalla encendida.

El servidor resuelve la MAC del teléfono con `arp` en el momento del registro;
no hay que copiarla ni pegarla en el firmware. La MAC queda en el JSON de
`/api/estado` (campo `mac`) y en `arp -a`; la vista de proyección no la muestra.

> La MAC del log de Arduino (`a0:f2:...`) es la del ESP32, no la del teléfono.

Si el alumno queda `FUERA` y en `/api/estado` su `mac` es `null`: el teléfono no
está en el Wi-Fi, está en datos móviles o el router aísla clientes. Probá
`arp -a` en la PC y abrí `http://192.168.1.3:8080/salud` desde el teléfono.

---

## 5. Dejar las 3 anclas en modo todas

Todas usan el mismo firmware; solo cambia `ANCLA_ID`:

```cpp
#define MODO_DESCUBRIR   2
#define ANCLA_ID         1
```

Subí. Después cambiá `ANCLA_ID` a **2** y subí a la segunda; y a **3** en la
tercera.

Las 3 tienen que tener:

- El mismo `WIFI_SSID` y `WIFI_PASS`.
- El mismo `SERVIDOR_IP` (`192.168.1.3`).
- Distinto `ANCLA_ID`.

No hace falta tocar `MAC_OBJETIVO`: en modo 2 el ancla manda muestras de todas
las MAC vistas y el servidor usa solo las de los alumnos registrados. Un
teléfono nuevo se detecta solo con abrir la página y confirmar.

Después desenchufalas de la PC y alimentalas con cargadores o power bank.
Ubicalas en triángulo, ~1 m de altura, lejos de metal, antena vertical.

En el panel, el alumno debe aparecer en **Pendientes** con `2/3` o `3/3` anclas
y, al confirmar, pasar a **Ya registrados**. La vista de proyección no muestra
`m/3`, RSSI ni MAC: para verlos, abrí `/api/estado` en la misma sesión del
docente.

---

## 6. Prueba en la página

1. Teléfono en el Wi-Fi 2.4, página abierta, pantalla encendida.
2. El panel muestra al alumno.
3. Esperá la confirmación (4 s por defecto).
4. La página pasa de **“Verificando presencia”** a **“Presencia confirmada”**.
5. El nombre pasa de **Pendientes** a **Ya registrados** y sube el contador Dentro.

| Situación | Qué se ve |
|---|---|
| Teléfono adentro, 3 anclas | Pendiente con 2/3 o 3/3 anclas → Ya registrado |
| Solo 1 ancla | Pendiente Dudoso (1/3 anclas) |
| Teléfono en el pasillo, antes de confirmar | Fuera o Dudoso |
| Pantalla apagada | Sin señal en < 10 s |

> El panel de proyección no muestra `m/3`, RSSI ni MAC. Para los valores crudos,
> abrí `/api/estado` en la misma sesión del docente.

> Al confirmar `DENTRO`, la asistencia se congela. Para volver a probar `FUERA`,
> usá **Nueva sesión** y registrate de nuevo.

Si el alumno queda `DUDOSO` con 1/3 anclas y el teléfono está adentro, bajá `UMBRALES` en `sim/servidor.py`
(por ejemplo, −70) y reiniciá el servidor. Si el pasillo figura `DENTRO`, subilo
(por ejemplo, −60).

---

## 7. Tailscale Funnel

Con el servidor en 8080:

```powershell
tailscale funnel --bg 8080
tailscale funnel status
```

Abrí el panel desde otra red:

```
https://<equipo>.<tailnet>.ts.net/?clave=demo
```

El QR de los alumnos sigue siendo:

```
http://192.168.1.3:8080/a?t=...
```

No pongas Funnel en el QR. Si el alumno abre la página por Funnel, el servidor
no puede resolver su MAC local y lo marca `FUERA`.

Al terminar:

```powershell
tailscale funnel reset
```

---

## 8. Si el COM aparece y desaparece

| Patrón | Causa | Solución |
|---|---|---|
| Cada ~20 s | El sketch viejo reiniciaba por no conectar al Wi-Fi | Cerrá y abrí el sketch actualizado; revisá SSID/clave/2.4 GHz |
| Solo al abrir el Serial | USB CDC nativo: reset por DTR | Normal; cerrá/reabrí; seleccioná el COM |
| Cambia COM3 → COM4 | Re-enumeración nativa | Seleccioná el puerto nuevo |
| Al tocar el cable | Cable/puerto | Cable de datos; otro puerto; hub con alimentación |
| No vuelve / no carga | Boot loop, crash o alimentación | BOOT+RESET; subí Blink; otro cable/puerto/hub |
| Queda en `waiting for download` | El upload por CLI dejó la placa en modo descarga | Apretá **RESET** o desenchufá/reconectá el USB sin tocar BOOT |

Prueba de aislamiento: subí **File → Examples → 01.Basics → Blink**. Si el COM
queda estable, el hardware está bien; el problema era el Wi-Fi/sketch. Si también
desaparece, es cable, puerto, driver o alimentación.

---

## 9. Problemas frecuentes

| Síntoma | Causa | Solución |
|---|---|---|
| El teléfono no abre la URL | Otra red/firewall/datos móviles | Wi-Fi 2.4; datos apagados; TCP 8080 |
| El alumno queda `SIN_SEÑAL` | Anclas no llegan | Misma LAN; `SERVIDOR_IP=192.168.1.3`; UDP 5005 |
| Todo `SIN_SEÑAL` | Página cerrada/pantalla apagada/MAC mal | Página abierta; revisar `mac` en `/api/estado` y `arp -a` |
| `DUDOSO` con 1/3 anclas adentro | Umbral alto/ancla bloqueada | Bajar `UMBRALES`; revisar ubicación |
| Pasillo `DENTRO` | Pared fina/umbral bajo | Subir umbral; verificación visual |
| El C3 no conecta | 5 GHz/SSID/clave/eduroam | Usar 2.4 GHz; revisar SSID/clave; no es enterprise |
| Funnel 404 | App/puerto/Funnel | App en 8080; `tailscale funnel status` |
| Funnel muestra `FUERA` | Es remoto, sin MAC local | Usar el QR de la LAN |

---

## 10. Checklist

- [ ] Wi-Fi 2.4 GHz identificado; SSID y clave reales.
- [ ] Sketch con `WIFI_SSID`, `WIFI_PASS` y `SERVIDOR_IP "192.168.1.3"`.
- [ ] Primer C3 en modo descubrir; Serial 115200; conecta y muestra canal 1–13.
- [ ] Servidor `--real --ip 192.168.1.3 --ssid "Personal-288"`.
- [ ] Firewall TCP 8080/UDP 5005.
- [ ] Teléfono en el Wi-Fi 2.4; abre la página; alumno registrado en el panel (MAC en `/api/estado`).
- [ ] 3 C3 en modo todas (`MODO_DESCUBRIR 2`), `ANCLA_ID` 1/2/3.
- [ ] Panel: alumno en **Ya registrados**; 3/3 anclas en la tarjeta.
- [ ] Probado `FUERA`/`DUDOSO` con Nueva sesión.
- [ ] Tailscale Funnel y `tailscale funnel reset`.

---

## 11. Alternativa: notebook con hotspot Wi-Fi

Esta PC **no tiene Wi-Fi**, así que no puede crear un hotspot. Si usás una
notebook con Wi-Fi, el servidor puede correr ahí y publicar un hotspot 2.4 GHz
para las 3 anclas y los teléfonos:

- SSID del hotspot, 2.4 GHz, IP normalmente **192.168.137.1**.
- Firmware `WIFI_SSID "<hotspot>"`, `SERVIDOR_IP "192.168.137.1"`.
- Servidor `--real --ip 192.168.137.1 --ssid "<hotspot>"`.
- 3 anclas + 5 teléfonos = 8 clientes (límite de Windows); para 6+ usá un AP.

El procedimiento completo, incluido el Internet del celular por USB, está en
[`06-notebook-hotspot.md`](06-notebook-hotspot.md). El hotspot AULA de una
notebook es un caso particular de ese mismo esquema
(ver [`01-arquitectura.md`](01-arquitectura.md), secciones 9.1 y 9.2).

---

## 12. Al terminar

```powershell
# servidor
Ctrl+C

# otra terminal
tailscale funnel reset
```

Apagá las anclas y borrá logs/datos si no los necesitás.
