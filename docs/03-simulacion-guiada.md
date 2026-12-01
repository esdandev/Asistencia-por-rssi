# 03 · Simulación guiada y puesta en marcha

> **Para la prueba actual:** la PC está en **Ethernet 192.168.1.3** y las anclas
> y el teléfono en el **Wi-Fi 2.4 GHz del router**. Seguí el runbook
> [`05-primera-prueba-pc.md`](05-primera-prueba-pc.md). Esta guía usa el hotspot
> **AULA** (`192.168.137.1`) como ejemplo de red controlada; si usás el Wi-Fi del
> router, cambiá IP y SSID como se indica en el acto 5.2.

> Esta guía va de la simulación sin hardware hasta el ensayo real con 3 anclas,
> el hotspot **AULA** y 5 teléfonos. Está pensada para hacerla en orden. Cada
> acto tiene un resultado esperado; si no coincide, mirá la sección de problemas.

---

## 0. Qué prueba y qué no prueba la simulación

| Prueba | La simulación | El hardware real |
|---|---|---|
| Flujo QR → nombre → registro | Sí | Sí |
| Panel en vivo, SSE, votación | Sí | Sí |
| Reglas de un nombre/dispositivo | Sí | Sí |
| `DENTRO` / `DUDOSO` / `FUERA` | Sí (RSSI sintético) | Sí (RSSI real) |
| Umbrales `T1/T2/T3` | No | Sí |
| Tasa de tramas, 5 GHz, MAC real | No | Sí |
| Falsos dentro / sensibilidad | No | Sí |
| Tailscale/Funnel y red | Parcial | Sí |

La simulación usa posiciones virtuales y un modelo `A/n` de juguete para generar
RSSI. **No** sirve para afirmar precisión. Sirve para validar la app, la
identidad y la lógica de decisión antes de gastar tiempo en el aula.

---

## 1. Requisitos

- Windows/macOS/Linux con Python 3.10+.
- `qrcode` y Pillow para el QR:
  ```powershell
  python -m pip install "qrcode[pil]"
  ```
- Un teléfono en el **Wi-Fi AULA** (el hotspot de la notebook).
- Para el acto real: 3 ESP32-C3, 3 cables USB-C de datos, 3 cargadores/power
  bank, el hotspot AULA y una notebook.
- Para Tailscale: Tailscale instalado y Funnel habilitado (opcional).

---

## Acto 1 · La lógica, sola

```powershell
cd C:\Users\danie\Desktop\Daniel\Projects\Comunicacion
python sim\presencia.py
```

Salida esperada:

```
presencia.py: autotest OK
```

Qué prueba:

- Un RSSI de −60 supera un umbral de −70; uno de −75 no.
- 3/3 o 2/3 anclas detectan → `DENTRO`.
- 1/3 → `DUDOSO`; 0/3 → `FUERA`.
- Si faltan anclas con muestras → `DUDOSO`, no `DENTRO`.

---

## Acto 2 · Simulación completa en la notebook

### 2.1 Arrancar el hotspot AULA

1. Configuración → Red e Internet → Punto de acceso móvil.
2. Nombre: **AULA**; clave WPA2.
3. Compartir Internet desde Ethernet/USB (no la misma Wi-Fi).
4. Si el adaptador permite, banda **2.4 GHz**.
5. Averiguá la IP del hotspot:
   ```powershell
   ipconfig
   ```
   En Windows ICS suele ser `192.168.137.1`. Si es otra, usala en `--ip`.

### 2.2 Arrancar el servidor

```powershell
python sim\servidor.py --ip 192.168.137.1 --clave demo --confirmar 4
```

Salida esperada:

```
Panel docente : http://192.168.137.1:8080/?clave=demo
Página alumno : http://192.168.137.1:8080/a?t=...
QR            : http://192.168.137.1:8080/qr.png
Anclas UDP    : 0.0.0.0:5005
Modo          : SIMULACIÓN
Umbrales      : [-70.0, -70.0, -70.0] dBm; mínimo 2 anclas
```

Abrí el panel. Si el puerto 8080 está ocupado, usá `--puerto 8090`.

### 2.3 Escanear y registrarse

1. En el teléfono, conectate a **AULA**.
2. Escaneá el QR del panel (o abrí la URL “Página alumno”).
3. Elegí **Agustina Acosta** y confirmá.

Qué debería pasar:

| Momento | Panel | Teléfono |
|---|---|---|
| 0 s | Aparece en **Pendientes** como Sin señal o Verificando | “Verificando presencia” |
| 1–2 s | Tarjeta en **Verificando** con la barra de progreso y `2/3` o `3/3` anclas | “Verificando…” |
| ~4 s | Pasa a **Ya registrados**; sube el contador Dentro | “Presencia confirmada” |
| Movimiento | Barra **Simulación** al pie | Cambia el mensaje |

El simulador asigna una posición virtual, genera RSSI para las 3 anclas y el
servidor aplica los umbrales. **La decisión no está guionada**: sale de contar
cuántas anclas superan su umbral.

### 2.4 Leer el panel

La vista de proyección muestra:

| Elemento | Qué significa |
|---|---|
| **Contador** | Alumnos `DENTRO` sobre el total de la lista del curso |
| **Barra** | Un segmento por banco: verde (`DENTRO`), azul (`VERIFICANDO`), ámbar (`DUDOSO`), rojo (`FUERA`), gris (`SIN_SEÑAL`) o vacío (sin escanear) |
| **Pendientes** | Alumnos registrados que todavía no confirmaron; la tarjeta muestra el estado y las anclas que detectan (`k/3`). Si está verificando, también la barra de progreso |
| **Ya registrados** | Alumnos confirmados; la asistencia ya está congelada |
| **Sin escanear** | Nombres de la lista que todavía no abrieron el QR |
| **QR** | Código de la sesión; clic o **Ampliar QR** lo abre a pantalla completa |

No hay mapa ni posición: el sistema no estima coordenadas.

La proyección **no** muestra MAC, RSSI ni `m/3`. Si necesitás esos datos para
calibrar, abrí `/api/estado` en la misma sesión del docente: el JSON trae `mac`,
`rssi`, `detecta`, `anclas_muestras`, `anclas_ok`, `progreso` y `restante`.

### 2.5 Provocar los estados

Con el alumno registrado, usá la barra **Simulación** al pie del panel: elegí el
nombre y tocá **aula**, **borde** o **fuera**.

- **aula** → las 3 anclas detectan → `VERIFICANDO` → `DENTRO`.
- **borde** → solo A1 detecta (puerta/pasillo) → `DUDOSO`.
- **fuera** → ninguna detecta → `FUERA`.

> Al llegar a `DENTRO` la asistencia **se congela**: el servidor ya no reevalúa
> a ese alumno, aunque cierre la página o apague el teléfono. La barra de
> simulación lo **desconfirma** para poder mostrar la reclasificación; es una
> comodidad de la demo. En el aula real, una asistencia confirmada no se revierte.

### 2.6 Nueva sesión

“Nueva sesión”:

- Borra los registros.
- Genera un token nuevo.
- Cambia el QR.
- El QR viejo deja de funcionar (403 “QR vencido”).

Probalo: guardá la URL vieja, hacé “Nueva sesión”, abrila de nuevo. Debe fallar.

---

## Acto 3 · Reglas y fallas

### 3.1 Un nombre, un dispositivo

| Prueba | Cómo | Esperado |
|---|---|---|
| Recargar la página | F5 en el mismo teléfono | Mismo nombre, mismo estado |
| Otro teléfono, mismo nombre | Incógnito o segundo teléfono | 409: “ya fue registrado desde otro dispositivo” |
| Mismo teléfono, otro nombre | Borrar `localStorage` y recargar (en real, la MAC lo detecta) | En simulación puede pasar; en real se rechaza por MAC |
| Dos nombres, mismo `device_id` | Script/consola | 409 |

En la simulación la MAC se deriva del `device_id`, así que borrar el
almacenamiento simula otro teléfono. En el aula real, la MAC de la asociación es
la misma y el servidor rechaza el segundo nombre.

### 3.2 Ancla caída

En otra terminal, otro puerto y otro UDP:

```powershell
python sim\servidor.py --puerto 8767 --udp 5007 --ip 192.168.137.1 --sin-ancla 2
```

Registrá un alumno. Debe quedar en `DUDOSO` con “solo 2 ancla(s) con muestras”,
aunque las 2 activas detecten. Es la regla conservadora: si falta una ancla, no
se confirma `DENTRO`.

### 3.3 Ruido alto

```powershell
python sim\servidor.py --puerto 8768 --udp 5008 --ip 192.168.137.1 --ruido 6
```

El RSSI sintético salta más; aparecen más `DUDOSO`. Sirve para explicar por qué la
mediana y el margen importan. No es una medición real.

### 3.4 Confirmación larga

```powershell
python sim\servidor.py --puerto 8769 --udp 5009 --ip 192.168.137.1 --confirmar 20
```

El alumno queda `VERIFICANDO` 20 s. Es una ventana larga para observar la
transición; el valor actual del proyecto es 4 s (3-4 s).

### 3.5 Reinicio

Cortá el servidor con `Ctrl+C` y arrancalo de nuevo. La página del alumno queda
con un `device_id` que el servidor no conoce: al recargar, vuelve al formulario.
El token también cambia; el QR viejo no sirve.

---

## Acto 4 · Hardware real: una ancla

### 4.1 Material

- 1 ESP32-C3 SuperMini.
- 1 cable USB-C **de datos**.
- El hotspot AULA.
- La notebook con el servidor.
- 1 teléfono.

### 4.2 Preparar AULA

- 2.4 GHz, canal fijo si se puede.
- Sin aislamiento de clientes.
- Anotá SSID, clave y la IP de la notebook (`ipconfig`).
- Verificá que el teléfono y la notebook se ven (`ping`).

### 4.3 Flashear el modo descubrir

1. Instalá Arduino IDE 2.x y el core ESP32.
2. Placa: **ESP32C3 Dev Module**.
3. Opciones: USB CDC On Boot **Enabled**, Flash 4 MB.
4. Abrí `firmware/sniffer_c3/sniffer_c3.ino`.
5. Editá:
   ```cpp
   #define WIFI_SSID     "AULA"
   #define WIFI_PASS     "TU-CLAVE"
   #define SERVIDOR_IP   "192.168.137.1"   // IP del hotspot
   #define ANCLA_ID      1
   #define MODO_DESCUBRIR 1
   ```
6. Subí el sketch y abrí el monitor Serial a **115200**.

Salida esperada:

```
Ancla 1 · modo DESCUBRIR
Conectando a AULA
.......
IP 192.168.137.50 · canal 6 · RSSI AP -45 dBm
Sniffer activo. Abrí la página del alumno para generar tráfico.
```

Si dice “no conecta”: SSID/clave, 2.4 GHz o el hotspot no está disponible.
Si `canal > 14`: el hotspot está en 5 GHz; el C3 no puede.

### 4.4 Encontrar la MAC del teléfono

1. En el teléfono, abrí la página del alumno (`http://IP:8080/a?t=...`).
2. Dejá la pantalla encendida y la página en primer plano.
3. En el monitor Serial deberían aparecer MACs y RSSI:
   ```
   aa:bb:cc:dd:ee:ff  -52 dBm
   aa:bb:cc:dd:ee:ff  -54 dBm
   ```
4. Identificá la del teléfono: es la que se repite cada ~500 ms y cuyo RSSI
   cambia al alejarte. Si hay dudas, compará con la lista de clientes del hotspot
   o con `arp -a` en la notebook.

### 4.5 Modo objetivo y servidor real

1. En el sketch:
   ```cpp
   #define MODO_DESCUBRIR 0
   #define MAC_OBJETIVO "aa:bb:cc:dd:ee:ff"
   ```
2. Subí de nuevo.
3. En la notebook:
   ```powershell
   python sim\servidor.py --real --ip 192.168.137.1 --clave demo
   ```
4. En el teléfono, registrate. El servidor resuelve la MAC por ARP y empieza a
   aceptar las muestras UDP.
5. En el panel (y en `/api/estado` si querés ver `m/3` y RSSI):

| Situación | Esperado |
|---|---|
| 1 ancla, teléfono cerca | Pendiente con 1/3 anclas → `DUDOSO` |
| 3 anclas, dentro | Pendiente con 3/3 anclas → `VERIFICANDO` → `DENTRO` |
| Teléfono al pasillo | `FUERA` o `DUDOSO` |
| Teléfono con pantalla apagada | `SIN_SEÑAL` en < 10 s |
| MAC equivocada | `SIN_SEÑAL`; el servidor imprime “MAC no registrada” |

En el servidor real la consola muestra las primeras muestras de MACs no
registradas; también sirve para descubrir la MAC.

### 4.6 Repetir con las 3 anclas

- Cambiá `ANCLA_ID` a 2 y 3; subí el mismo sketch a cada placa.
- Ubicalas en triángulo, ~1 m de altura, lejos de metal, antena vertical.
- Verificá que las tres estén en el mismo canal (`WiFi.channel()`).
- En el panel, el alumno debe pasar a Verificando con 3/3 anclas y luego a Ya registrados. El `m/3` crudo está en `/api/estado`.
- Si una no aparece: alimentación, SSID, IP del servidor, canal o MAC objetivo.

### 4.7 Medición mínima de la semana 1

Con la página abierta y el teléfono en la mano:

| Distancia | Muestras/s | RSSI medio | Observación |
|---|---|---|---|
| 1 m | | | |
| 3 m | | | |
| 6 m | | | |

Repetí con 2 modelos de teléfono. Guardá los CSV/Serial. Este es el dato que
decide el go/no-go. Si a 6 m no llega a 1 muestra/s, no sigas a los umbrales:
primero resolvé la radio.

---

## Acto 5 · Red y Tailscale

### 5.1 Hotspot AULA (5 alumnos)

> 3 anclas + 5 teléfonos = 8 clientes, el límite habitual del hotspot de Windows.
> Para 6 o más, usá un AP/router.

- Configuración → Red e Internet → Punto de acceso móvil.
- Compartir Ethernet/USB (no la misma Wi-Fi).
- 2.4 GHz si el adaptador lo permite.
- IP típica: `192.168.137.1`; verificá con `ipconfig`.
- Arrancá con `--ip 192.168.137.1`.
- Probalo con 5 teléfonos antes de prometer más.

### 5.2 Wi-Fi del lugar (opcional)

Si en vez del hotspot AULA usás el Wi-Fi del aula/edificio, **el código es el
mismo**; cambian la IP, el SSID del firmware, el QR y el firewall.

**Qué cambiar:**

| Qué | Cómo |
|---|---|
| IP del QR | `ipconfig` en la notebook; `--ip <IP-LUGAR>` |
| SSID en la UI | `--ssid "WIFI-LUGAR"` |
| Firmware | `WIFI_SSID`, `WIFI_PASS` y `SERVIDOR_IP "<IP-LUGAR>"`; reflashear las 3 |
| Firewall | TCP 8080 y UDP 5005 |
| QR | regenerarlo con la IP del lugar |

**Requisitos:**

- **2.4 GHz** para el mismo SSID. Si el teléfono está en 5 GHz y las anclas en
  2.4, las anclas no ven el tráfico. Band steering off o SSID 2.4-only.
- **Sin aislamiento de clientes**: teléfono y anclas deben llegar a la notebook.
  Si la notebook va por Ethernet y el AP solo aísla wireless-to-wireless, puede
  funcionar; probalo.
- **WPA2-PSK**: el sketch no implementa WPA2-Enterprise (eduroam) ni portal
  cautivo. Si es eduroam, usá AULA/router o agregá 802.1X.
- **Misma LAN/L2**: ARP debe resolver la MAC del teléfono.
- **IP estable** de la notebook; si cambia, cambia el QR y `SERVIDOR_IP`.

**Comando:**

```powershell
python sim\servidor.py --real --ip <IP-LUGAR> --ssid "WIFI-LUGAR" --clave demo
```

**Prueba de 10 minutos:**

1. Notebook al Wi-Fi del lugar; `ipconfig`; anotá la IP.
2. Teléfono al mismo SSID; `ping <IP>`; abrí `http://<IP>:8080/salud`.
3. Un C3 al mismo SSID; en el Serial `IP ... canal ...`; el servidor recibe UDP.
4. `arp -a <IP-del-teléfono>` devuelve la MAC del teléfono.
5. Confirmá que el teléfono está en 2.4 GHz.
6. Si el AP aísla clientes, hay portal o es WPA2-Enterprise, **no sigas**: usá
   AULA o un router propio.

> En el resto de la guía, `<IP-AULA>` significa la IP de la notebook en la red
> elegida (AULA o Wi-Fi del lugar).

### 5.3 Para 30–40 alumnos

- El hotspot de Windows suele limitar a ~8 clientes.
- Para 30–40: router/AP 2.4 GHz, canal fijo, 20 MHz, aislamiento off.
- La aplicación no cambia; solo la red y la IP del QR.
- Decilo en el informe: la prueba fue 5; la escala requiere AP.

### 5.4 Tailscale Funnel (solo panel docente)

```powershell
tailscale status
tailscale funnel --bg 8080
tailscale funnel status
```

Abrí `https://<equipo>.<tailnet>.ts.net/?clave=demo`. El panel debe funcionar.

**Prueba clave:** abrí la página del alumno por la URL de Funnel. En modo
`--real` (sin simulador), el servidor no puede resolver la MAC local; el alumno
queda `origen: remoto` y `FUERA` con “sin MAC en la red del aula”. Eso es
correcto: Funnel no sirve para verificar presencia.

Al terminar:

```powershell
tailscale funnel reset
```

Si solo querés verlo desde tus dispositivos, usá `tailscale serve --bg 8080`.

### 5.5 El QR correcto

- Debe contener `http://<IP-AULA>:8080/a?t=<token>`.
- **No** la URL de Funnel.
- Si la IP del hotspot cambia, regenerá la sesión.
- Si el panel está en Funnel, el QR sigue apuntando a AULA; el alumno que está en
  el aula lo abre directo.

---

## Acto 6 · Ensayo general

### 6.1 Antes

- [ ] Hotspot AULA encendido; 2.4 GHz; IP anotada.
- [ ] Notebook con firewall TCP 8080 y UDP 5005.
- [ ] 3 anclas con `ANCLA_ID` 1/2/3 y la misma MAC objetivo (o watchlist).
- [ ] 5 teléfonos cargados; Wi-Fi AULA; datos móviles apagados.
- [ ] Panel proyectado o en el teléfono del docente.
- [ ] Lista de nombres actualizada.
- [ ] Un observador con planilla.

### 6.2 Guion (45 min)

1. **5 min** - Encender todo; verificar 3/3 anclas (o `m/3` en `/api/estado`).
2. **10 min** — Los alumnos escanean, eligen su nombre y confirman.
3. **15 min** — El observador anota el estado y la latencia de cada uno.
4. **10 min** — Pruebas dirigidas:
   - un alumno que todavía no confirmó va al pasillo → `FUERA`/`DUDOSO`;
   - un alumno bloquea el teléfono → `SIN_SEÑAL`;
   - un “infiltrado” intenta registrar el nombre de un ausente desde su
     teléfono → el sistema lo muestra `DENTRO` (limitación conocida);
   - se desenchufa un ancla → `DUDOSO` (2/3 anclas).
5. **5 min** — Cierre; “Nueva sesión”; limpieza.

### 6.3 Planilla para el informe

El panel de proyección no muestra `k/3`, `m/3` ni RSSI; para completar la
planilla, consultá `/api/estado` en la misma sesión del docente o anotá el estado
visible en el panel.

| Alumno | Hora registro | Estado a los 30 s | Latencia | `k/3` | `m/3` | RSSI A1/A2/A3 | Observación |
|---|---|---|---|---|---|---|---|
| A1 | | | | | | | |
| A2 | | | | | | | |
| … | | | | | | | |

Registrá también:

- Cantidad de `DENTRO`, `DUDOSO`, `FUERA`, `SIN_SEÑAL`.
- Falsos dentro (alguien del pasillo que figuró `DENTRO`).
- Falsos fuera (alguien del aula que nunca confirmó).
- Teléfonos que cambiaron de MAC.
- Errores de usabilidad.

### 6.4 Al terminar

```powershell
# en el servidor
Ctrl+C
tailscale funnel reset
```

- Borrar nombres/MACs si no se necesitan.
- Guardar CSV y planilla.
- Anotar la configuración exacta (hotspot, canal, versiones, firmware, umbrales).

---

## Problemas frecuentes

| Síntoma | Causa probable | Solución |
|---|---|---|
| El teléfono no abre la URL | Otra red, firewall, IP equivocada | Wi-Fi AULA; regla TCP 8080; `--ip` correcto |
| El QR abre pero queda `SIN_SEÑAL` | 5 GHz, pantalla apagada, MAC distinta, ancla sin canal | Forzar 2.4; pantalla encendida; comparar MAC; `WiFi.channel()` |
| Todos `FUERA` | Hotspot en 5 GHz o teléfonos en datos móviles | 2.4 GHz; datos apagados; URL de AULA |
| El alumno queda `SIN_SEÑAL` | Anclas no llegan al servidor | `ping`; firewall UDP 5005; misma red |
| Pendiente con 2/3 anclas | Ancla caída o fuera de alcance | Alimentación; ubicación; `SERVIDOR_IP` |
| `DUDOSO` con 1/3 anclas adentro | Umbral muy alto o ancla bloqueada | Bajar `T_i`; revisar ubicación |
| Casi todos `DUDOSO` | Falta un ancla o umbrales muy estrictos | 3.ª ancla; ajustar umbrales |
| Pasillo figura `DENTRO` | Pared fina o umbral bajo | Subir `T_i`; verificación visual |
| El panel no actualiza | SSE bloqueado o servidor sin muestras | `/salud`; `/api/estado`; consola |
| QR 403 “vencido” | Token viejo o servidor reiniciado | “Nueva sesión”; nuevo QR |
| Funnel 404 | App no escucha en 0.0.0.0 o puerto mal | `--puerto`; `tailscale funnel status` |
| `arp -a` no muestra la MAC | Otra subred, aislamiento, VPN | Misma red; isolation off; desactivar VPN |
| La página del alumno no late | Pestaña en segundo plano | Primer plano; pantalla encendida |
| Dos nombres desde el mismo teléfono | Regla de dispositivo | Esperado; un teléfono por alumno |
| El nombre ya está registrado | Otra sesión/dispositivo | “Nueva sesión” o liberar el nombre |
| `qrcode` no instalado | Falta dependencia | `pip install "qrcode[pil]"` |
| Acentos raros en la consola | Codificación de Windows | `chcp 65001`; el navegador está bien |
| Chrome intenta HTTPS | “Always use HTTPS” | Desactivarlo o usar otro navegador |

---

## Qué guardar para el informe

- Captura del panel con 5 alumnos en distintos estados.
- Tabla de la semana 1: distancia, muestras/s, RSSI, desvío.
- Tabla de umbrales por ancla: adentro/afuera, `T_i`, margen.
- Matriz de confusión de la prueba 9/6/6.
- Histograma/CDF de latencia de confirmación.
- Casos de `DUDOSO`, `FUERA` y `SIN_SEÑAL` con su causa.
- Fotos de la instalación (anclas, alturas, aula).
- Configuración de red (AULA, IP, canal, router, versiones).
- Limitaciones observadas y qué harías distinto.

---

## Limpieza

- `Ctrl+C` en el servidor.
- `tailscale funnel reset`.
- Apagar el hotspot.
- Borrar logs y CSV con nombres.
- No subir al repositorio datos personales.
