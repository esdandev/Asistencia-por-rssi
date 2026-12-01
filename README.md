# Asistencia en el aula por presencia Wi-Fi con 3 ESP32-C3

Adaptación del TFI **“Localización en interiores mediante RSSI”** a un registro
de asistencia:

1. El docente abre un panel y muestra un **QR**.
2. Cada alumno escanea el QR, elige su nombre y acepta la asistencia.
3. Tres **ESP32-C3 SuperMini** escuchan la señal Wi-Fi del teléfono y deciden si
   está **dentro del aula**, **dudoso** o **fuera**.
4. El panel del docente se actualiza en vivo.

**No se usa trilateración.** Para la asistencia no hace falta una coordenada: cada
ancla compara el RSSI mediano del teléfono contra un umbral calibrado y el
servidor cuenta cuántas anclas lo detectan. Es más simple y más robusto que
estimar una posición con RSSI ruidoso.

---

## La decisión clave

| Pregunta | Respuesta |
|---|---|
| ¿Quién emite? | El teléfono, con el tráfico normal de la página (latido cada 500 ms). |
| ¿Quién mide? | Las 3 ESP32-C3, en modo promiscuo, leyendo el RSSI de las tramas Wi-Fi. |
| ¿Qué decide? | Cuántas anclas superan su umbral: 0 → fuera, 1 → dudoso, 2 o 3 → dentro (con confirmación). |
| ¿Dónde se calcula? | En la notebook, con Python; el panel se actualiza por SSE. |
| ¿Qué red? | Hotspot **AULA** o **Wi-Fi del lugar** (2.4 GHz, sin aislamiento) |
| ¿Tailscale? | Solo para que el docente vea el panel desde afuera. **No** va en el QR. |

### Por qué no BLE

El TFI original usaba 3 balizas BLE y un teléfono que las escuchaba. Para 30
alumnos eso no escala: un navegador no puede emitir BLE ni escanear RSSI de forma
continua. Por eso el enlace se invierte: las anclas escuchan el Wi-Fi del
teléfono y el alumno solo abre una página.

### Por qué no trilateración

Con RSSI, la posición tiene errores de 2–5 m y puede “cruzar” una pared. Para
decidir si alguien está en el aula, una **votación de presencia** con umbrales por
ancla es más directa y fácil de explicar. La trilateración queda como antecedente
teórico del TFI, no como parte del sistema.

### Tailscale Funnel no va en el QR

Funnel actúa como proxy y el servidor ve `127.0.0.1`: se pierde la IP/MAC del
teléfono y no se puede verificar presencia. El QR apunta a la **IP del hotspot
AULA** (`http://192.168.137.1:8080/a?t=...`). Los alumnos no necesitan Tailscale:
están en el Wi-Fi del aula. Funnel queda para el panel del docente, con clave.

### 5 alumnos con hotspot, 30–40 con AP

Para la prueba alcanza el **hotspot de la notebook**, pero contá los clientes:
las 3 anclas también se conectan. Con 5 teléfonos son 8 clientes, justo el límite
habitual de Windows. Para **6 o más alumnos**, o para la versión de 30–40, usá un
**router/AP 2.4 GHz** dedicado (USD 25–60) y la notebook como servidor. La
aplicación es la misma; solo cambia la red.

### Opción B: Wi-Fi del lugar (si cumple los requisitos)

Si te conectás al Wi-Fi del aula/edificio en vez del hotspot AULA, el código es
el mismo; cambian cinco cosas:

| Qué | Cómo |
|---|---|
| IP del QR | `ipconfig` → IP de la notebook en esa red; `--ip <IP-LUGAR>` |
| SSID en la UI | `--ssid "WIFI-LUGAR"` |
| Firmware | `WIFI_SSID`, `WIFI_PASS` y `SERVIDOR_IP` en las 3 anclas; reflashear |
| Firewall | TCP 8080 y UDP 5005 en la notebook |
| QR | regenerarlo; debe apuntar a la IP del lugar, no a Funnel |

Requisitos:

- **2.4 GHz** para el mismo SSID. Si el lugar tiene dos SSID (por ejemplo
  `AULA-2.4` y `AULA-5`), usá el de 2.4 GHz para alumnos y anclas. Si el teléfono
  se asocia en 5 GHz y las anclas en 2.4, las anclas no ven su tráfico. Desactivá
  band steering o usá un SSID 2.4-only.
- **Sin aislamiento de clientes**: el teléfono y las anclas tienen que llegar a
  la notebook.
- **WPA2-PSK**; el sketch no implementa WPA2-Enterprise (eduroam) ni portal
  cautivo. Si el lugar usa eduroam, usá AULA/router o agregá soporte 802.1X.
- **Misma LAN/L2**: ARP debe resolver la MAC del teléfono (sin VLAN/guest).
- **IP estable** para la notebook; si cambia, cambia el QR y `SERVIDOR_IP`.

Prueba rápida: notebook al Wi-Fi del lugar → `ipconfig`; teléfono al mismo SSID →
`ping <IP>` y abrí `http://<IP>:8080/salud`; un C3 al mismo SSID → el servidor
recibe UDP; `arp -a <IP-del-teléfono>` devuelve la MAC. Si el teléfono está en
5 GHz o el AP aísla clientes, usá AULA o un router propio.

Con el Wi-Fi del lugar, el comando queda:

```powershell
python sim\servidor.py --real --ip <IP-LUGAR> --ssid "WIFI-LUGAR" --clave demo
```

Para esta PC en particular: `--ip 192.168.1.3 --ssid "Personal-288"`, y las anclas con
`SERVIDOR_IP "192.168.1.3"`.

y las 3 anclas se reflashean con `SERVIDOR_IP "<IP-LUGAR>"`. Tailscale Funnel
sigue siendo solo para el panel del docente.

---

## Inicio rápido (simulación, sin hardware)

Requisitos: Python 3.10+ y, para el QR, `qrcode` + Pillow.

```powershell
cd C:\Users\danie\Desktop\Daniel\Projects\Comunicacion
python sim\presencia.py
python sim\servidor.py --ip 192.168.1.3 --ssid "Personal-288" --clave demo
```

La PC está en **Ethernet 192.168.1.3**. El teléfono y las 3 anclas tienen que
estar en el **Wi-Fi 2.4 GHz** de la casa (SSID `Personal-288`, o el nombre real de tu
red). Si tu IP o SSID son otros, cambialos en `--ip`, `--ssid` y en el firmware.
El servidor imprime el panel, la página del alumno y el QR:

```
Panel docente : http://192.168.1.3:8080/?clave=demo
Página alumno : http://192.168.1.3:8080/a?t=...
QR            : http://192.168.1.3:8080/qr.png
Anclas UDP    : 0.0.0.0:5005
Modo          : SIMULACIÓN
```

Abrí el panel, escaneá el QR con el teléfono (Wi-Fi **Personal-288**) y elegí un nombre.
El simulador genera RSSI para las 3 anclas; el servidor aplica los umbrales y
clasifica. La barra **Simulación** al pie del panel mueve al alumno virtual: elegí
el nombre y tocá **aula / borde / fuera**:

- **aula** → las 3 anclas detectan → `VERIFICANDO` → `DENTRO`.
- **borde** → solo 1 ancla detecta (puerta/pasillo) → `DUDOSO`.
- **fuera** → ninguna detecta → `FUERA`.

### Interfaz actual

- **Panel docente** pensado para proyectar: contador de dentro, barra con un
  segmento por banco, tarjetas de pendientes con progreso y anclas que detectan,
  muro de ya registrados y QR grande (imagen real de `/qr.png`, ampliable con
  clic o con **Ampliar QR**).
- En **simulación** el panel muestra una franja ámbar y no se usan las anclas. En
  **real**, si todavía no llegaron muestras UDP, también avisa. Para la prueba
  real el servidor va con `--real`; la simulación es el valor por defecto. La
  ventana de confirmación es 4 s por defecto (3-4 s); podés ajustarla con
  `--confirmar`.
- **Página del alumno**: lista buscable, anillo de confirmación con cuenta
  regresiva, comprobante al confirmar y pantallas de dudoso/fuera/sin señal.
- La vista de proyección **no muestra MAC, RSSI ni `m/3`**. Para calibrar o
  diagnosticar, abrí `/api/estado` en la misma sesión del docente: el JSON trae
  `mac`, `rssi`, `detecta`, `anclas_muestras`, `anclas_ok`, `progreso` y
  `restante`. También podés usar `arp -a` para la MAC del teléfono.

La guía completa, con hardware real y Tailscale, está en
[`docs/05-primera-prueba-pc.md`](docs/05-primera-prueba-pc.md). Para usar una
notebook con hotspot en la facultad (Internet del celular por USB), seguí
[`docs/06-notebook-hotspot.md`](docs/06-notebook-hotspot.md). La guía general
de simulación y ensayos está en [`docs/03-simulacion-guiada.md`](docs/03-simulacion-guiada.md).

---

## Contenido

| Archivo | Qué contiene |
|---|---|
| [`docs/01-arquitectura.md`](docs/01-arquitectura.md) | Arquitectura, radio, identidad, umbrales, red AULA, anti-fraude, privacidad, BOM y checklist. |
| [`docs/02-plan-de-proyecto.md`](docs/02-plan-de-proyecto.md) | Plan de 5 semanas, hitos, experimentos, métricas, riesgos y presupuesto. |
| [`docs/03-simulacion-guiada.md`](docs/03-simulacion-guiada.md) | Guía de simulación, prueba real con ESP32-C3, Tailscale y ensayo general. |
| [`docs/04-cambios-en-el-informe.md`](docs/04-cambios-en-el-informe.md) | Qué cambiar del TFI original y cómo justificarlo ante la cátedra. |
| [`docs/05-primera-prueba-pc.md`](docs/05-primera-prueba-pc.md) | Runbook: Arduino IDE, 3 ESP32-C3, red actual/Ethernet 192.168.1.3, servidor y Tailscale Funnel. |
| [`docs/06-notebook-hotspot.md`](docs/06-notebook-hotspot.md) | Traslado a la facultad: notebook + tethering USB del celular + hotspot 2.4 GHz. |
| [GUIA - Configuracion de IP de las anclas ESP32-C3.docx](<GUIA - Configuracion de IP de las anclas ESP32-C3.docx>) | Guía de red, IP fija, firmware, puertos y puesta en marcha (v1.2, 01/12/2026). |
| [`sim/servidor.py`](sim/servidor.py) | Servidor + panel + página del alumno + simulador de anclas. |
| [`sim/presencia.py`](sim/presencia.py) | Detección por umbral, votación de anclas y autotest. |
| [`sim/estudiantes.txt`](sim/estudiantes.txt) | Lista de nombres editable. |
| [`firmware/sniffer_c3/`](firmware/sniffer_c3/) | Sketch Arduino de un ancla ESP32-C3 (descubrir MAC / enviar RSSI por UDP). |

El documento original (`TFI - TRILATERACION DE POSICIONES POR RSSI.docx`) queda
como versión 1 y fuente de la física, las fórmulas y la calibración.

---

## Cómo se decide

Cada 0,75 s, por alumno:

1. Se toma la mediana de las últimas 9 muestras de RSSI de cada ancla.
2. Cada ancla compara su mediana con su umbral (`T1`, `T2`, `T3`): detecta o no.
3. Se cuentan las anclas que detectan (`k`).
4. Si las 3 anclas tienen muestras recientes:
   - `k = 0` → `FUERA`
   - `k = 1` → `DUDOSO`
   - `k ≥ 2` → `VERIFICANDO` y, tras la ventana de confirmación (`--confirmar`;
     4 s por defecto, 3-4 s), `DENTRO`
5. Si falta alguna ancla con muestras → `DUDOSO` (no se arriesga un “dentro”).
6. Si no hay muestras → `SIN_SEÑAL`.

Al confirmar `DENTRO`, la asistencia **se congela**: si el alumno cierra la
página o apaga el teléfono después, no se pierde. No es un tracker continuo.

---

## Estado

- [x] Arquitectura de presencia (sin trilateración) y simulación end-to-end.
- [x] Panel en vivo, QR, página del alumno y reglas de un nombre/dispositivo.
- [x] Firmware de prueba de un ancla (descubrir MAC / enviar RSSI).
- [ ] Semana 1: verificar en el aula que el C3 ve las tramas y a qué tasa (go/no-go).
- [ ] Calibrar los 3 umbrales con el aula y los teléfonos reales.
- [ ] Lista de MACs dinámica por UDP (hoy el sketch de prueba usa una MAC fija).
- [ ] Ensayo con 5–6 alumnos y métricas de presencia.
- [ ] Versión 30–40 alumnos con router/AP.

## Seguridad y privacidad

- El panel se protege con `--clave`; no lo expongas sin clave con Funnel.
- El QR vale para la sesión; “Nueva sesión” invalida el anterior.
- Solo se usan MAC, RSSI y nombre; no se captura el contenido de las tramas.
- Avisá a los alumnos, guardá lo mínimo y borrá los datos al terminar.
- El sistema es una **ayuda** al registro: no impide criptográficamente que un
  compañero preste el teléfono. La arquitectura discute esa limitación.
