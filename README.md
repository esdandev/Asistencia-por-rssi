# Asistencia en el aula por presencia Wi-Fi

Sistema de registro de asistencia basado en la presencia del teléfono en una red
Wi-Fi de 2.4 GHz. Tres anclas ESP32-C3 escuchan el tráfico normal del teléfono,
miden el RSSI y el servidor decide si está **dentro del aula**, **dudoso** o
**fuera**. El docente muestra un QR y cada alumno elige su nombre.

No se usa trilateración: cada ancla compara el RSSI mediano contra un umbral y el
servidor cuenta cuántas anclas lo detectan. Es más simple y más robusto que
estimar una posición con RSSI ruidoso.

---

## Cómo funciona

1. El docente abre el panel y proyecta el QR de la sesión.
2. El alumno escanea el QR, elige su nombre y confirma la asistencia.
3. Las tres anclas escuchan el Wi-Fi del teléfono y envían las muestras de RSSI
   por UDP.
4. El servidor aplica los umbrales, cuenta las anclas que detectan y actualiza el
   panel en vivo por SSE.

| Pregunta | Respuesta |
|---|---|
| ¿Quién emite? | El teléfono, con el tráfico normal de la página (latido cada 500 ms). |
| ¿Quién mide? | Las 3 ESP32-C3, en modo promiscuo, leyendo el RSSI de las tramas Wi-Fi. |
| ¿Qué decide? | Cuántas anclas superan su umbral: 0 → fuera, 1 → dudoso, 2 o 3 → dentro. |
| ¿Dónde se calcula? | En el servidor, con Python; el panel se actualiza por SSE. |
| ¿Qué red? | Un AP de 2.4 GHz, sin aislamiento de clientes. |
| ¿Se usa trilateración? | No. Solo votación de presencia por umbrales. |

### Por qué no BLE

Un navegador móvil no puede emitir BLE ni escanear RSSI de forma continua, y no
escala a decenas de teléfonos. Por eso el enlace se invierte: las anclas escuchan
el Wi-Fi del teléfono y el alumno solo abre una página.

### Por qué no trilateración

Con RSSI, una posición tiene errores de varios metros y puede cruzar paredes.
Para decidir si alguien está en el aula, una votación con umbrales por ancla es
más directa y fácil de explicar. No hace falta una coordenada.

### QR y acceso remoto

El QR debe apuntar a la **IP local del servidor**. No pongas un túnel o proxy en
el QR: el servidor perdería la MAC del teléfono y no podría verificar presencia.
Para ver el panel desde afuera, usá una VPN o un túnel con autenticación.

---

## Requisitos

- Python 3.10 o superior.
- `qrcode` y Pillow para generar el QR.
- 3 placas ESP32-C3 SuperMini y cables USB de datos.
- Un AP o router Wi-Fi de **2.4 GHz**, sin aislamiento de clientes.
- Arduino IDE para cargar el firmware de las anclas.
- Una notebook o PC como servidor, con IP fija o reservada.

### Instalar Python y dependencias

En Windows, con `winget`:

```cmd
winget install -e --id Python.Python.3.12
```

Cerrá y volvé a abrir CMD, y después:

```cmd
py -m pip install "qrcode[pil]"
```

Si no tenés `winget`, instalá Python desde <https://www.python.org/downloads/>
y marcá **Add Python to PATH** durante la instalación.

Verificación rápida:

```cmd
py --version
py -c "import qrcode, PIL; print(qrcode.__version__, PIL.__version__)"
```

---

## Puesta en marcha

### 1. Lista de nombres

Editá `sim/estudiantes.txt`, un nombre por línea. Las líneas que empiezan con
`#` se ignoran.

> Antes de publicar el repositorio, reemplazá la lista por nombres ficticios. No
> subas nombres reales, MACs, IPs, SSID, claves, capturas ni QR de una sesión real.

### 2. Simulación, sin hardware

La simulación es el modo por defecto. El servidor genera RSSI sintético para las
tres anclas y permite probar toda la aplicación.

```powershell
cd <RUTA-DEL-PROYECTO>
python sim\presencia.py
python sim\servidor.py --ip <IP-DEL-SERVIDOR> --ssid "<SSID>" --clave <CLAVE>
```

El panel permite mover al alumno virtual con **aula**, **borde** y **fuera**:

- **aula** → las 3 anclas detectan → `VERIFICANDO` → `DENTRO`.
- **borde** → 1 ancla detecta → `DUDOSO`.
- **fuera** → ninguna detecta → `FUERA`.

La simulación sirve para validar la interfaz y el flujo, no la precisión del RF.

### 3. Prueba real con las anclas

```powershell
python sim\servidor.py --real --ip <IP-DEL-SERVIDOR> --ssid "<SSID>" --clave <CLAVE> --confirmar 4
```

- `--real` desactiva el simulador y usa los paquetes UDP de las anclas.
- `--ip` debe ser la IP local que va en el QR y la misma que usa el firmware.
- `--confirmar` es la ventana de presencia continua; por defecto son 4 s.
- Si el panel indica **Modo real sin muestras UDP**, revisá las anclas, la IP y el
  firewall.

### 4. Abrir el panel

El servidor imprime las direcciones al arrancar:

```text
Panel docente : http://<IP-DEL-SERVIDOR>:8080/?clave=<CLAVE>
Página alumno : http://<IP-DEL-SERVIDOR>:8080/a?t=<TOKEN>
QR            : http://<IP-DEL-SERVIDOR>:8080/qr.png
Anclas UDP    : 0.0.0.0:5005
```

El QR es grande y se puede ampliar a pantalla completa haciendo clic sobre él o
con **Ampliar QR**. “Nueva sesión” invalida el QR anterior.

---

## Configuración de las anclas

El firmware está en `firmware/sniffer_c3/`. Las tres placas usan el mismo sketch;
solo cambia `ANCLA_ID`.

```cpp
#define WIFI_SSID        "<SSID>"
#define WIFI_PASS        "<CLAVE-WIFI>"
#define SERVIDOR_IP      "<IP-DEL-SERVIDOR>"
#define SERVIDOR_PUERTO  5005
#define ANCLA_ID         1
#define MODO_DESCUBRIR   2
```

- `WIFI_SSID` y `WIFI_PASS`: la red de 2.4 GHz del aula.
- `SERVIDOR_IP`: la IP fija de la notebook.
- `ANCLA_ID`: 1, 2 y 3, distinto en cada placa.
- `MODO_DESCUBRIR 2`: mide todas las MAC vistas.

Cargá el sketch en la primera placa con `ANCLA_ID 1`, después cambiá a 2 y 3.
Todas deben quedar en la misma red y en el mismo canal.

### Firewall

Si usás Windows, habilitá:

- TCP **8080** para el panel y la página del alumno.
- UDP **5005** para las muestras de las anclas.

---

## Cómo se decide

Cada 0,75 s, por alumno:

1. Se toma la mediana de las últimas 9 muestras de RSSI de cada ancla.
2. Cada ancla compara su mediana con su umbral (`T1`, `T2`, `T3`).
3. Se cuentan las anclas que detectan (`k`).
4. Si las 3 anclas tienen muestras recientes:
   - `k = 0` → `FUERA`
   - `k = 1` → `DUDOSO`
   - `k ≥ 2` → `VERIFICANDO` y, tras la ventana de confirmación, `DENTRO`
5. Si falta un ancla con muestras → `DUDOSO`.
6. Si no hay muestras → `SIN_SEÑAL`.

Los umbrales por defecto son **-70 dBm** y la confirmación es de **4 s**. Se
pueden ajustar en `sim/servidor.py` y con `--confirmar`.

Bajar el umbral hace el sistema más sensible, pero también aumenta el riesgo de
detectar teléfonos que están fuera del aula. Calibrá con el aula y los teléfonos
reales.

Al confirmar `DENTRO`, la asistencia **se congela**: si el alumno cierra la
página o apaga el teléfono después, no se pierde. No es un tracker continuo.

---

## Interfaz

- **Panel docente:** contador de alumnos dentro, barra de bancos, pendientes con
  progreso y anclas que detectan, muro de ya registrados y QR grande y ampliable.
- **Página del alumno:** lista de nombres buscable, anillo de confirmación con
  cuenta regresiva, comprobante al confirmar y estados de dudoso, fuera y sin
  señal.
- **Diagnóstico:** la vista de proyección no muestra MAC, RSSI ni `m/3`. Para
  calibrar, abrí `/api/estado` en la misma sesión del docente; el JSON incluye
  `mac`, `rssi`, `detecta`, `anclas_muestras`, `anclas_ok`, `progreso` y
  `restante`. También podés usar `arp -a` para la MAC del teléfono.

---

## API

| Método | Ruta | Quién | Función |
|---|---|---|---|
| GET | `/` | Docente | Panel protegido con clave |
| GET | `/a?t=<token>` | Alumno | Página de asistencia |
| GET | `/qr.png` | Docente | QR de la sesión |
| GET | `/eventos` | Docente | Actualizaciones SSE |
| GET | `/api/estado?device=` | Alumno | Estado de su registro |
| GET | `/api/estado` | Docente | Snapshot completo |
| POST | `/api/asistencia` | Alumno | Registrar nombre y dispositivo |
| POST | `/api/latido?device=` | Alumno | Latido para generar tráfico |
| POST | `/api/mover` | Docente | Mover alumno virtual (solo simulación) |
| POST | `/api/nueva-sesion` | Docente | Nuevo token y QR |
| GET | `/salud` | Público | Health check |

Las rutas del docente requieren la cookie de la clave. La página del alumno
requiere el token de la sesión.

---

## Estructura

```text
sim/
  servidor.py        # servidor, panel, página del alumno y simulador
  presencia.py       # lógica de umbrales, votación y autotest
  estudiantes.txt    # lista de nombres de ejemplo
firmware/
  sniffer_c3/        # sketch de un ancla ESP32-C3
```

---

## Escalabilidad

Para pruebas pequeñas alcanza con el hotspot de la notebook, pero contá los
clientes: las 3 anclas también se conectan. El hotspot de Windows suele aceptar
alrededor de 8 clientes.

Para aulas grandes o para decenas de alumnos, usá un AP/router de 2.4 GHz
dedicado y dejá la notebook como servidor. La aplicación es la misma; cambian la
red, la IP del QR y el firmware.

---

## Seguridad y privacidad

- Protegé el panel con `--clave` y no lo expongas sin autenticación.
- El QR vale para la sesión; “Nueva sesión” invalida el anterior.
- Solo se usan nombre, MAC y RSSI. No se captura el contenido de las tramas.
- Avisá a los alumnos, guardá lo mínimo y borrá los datos al terminar.
- El sistema es una **ayuda** al registro: no impide criptográficamente que un
  compañero preste el teléfono.
- No publiques listas de nombres reales, IPs, SSID, claves, MACs, logs ni capturas
  con datos de una sesión real.

---

## Problemas frecuentes

| Síntoma | Causa probable | Solución |
|---|---|---|
| El panel dice “Simulación” y valida sin anclas | Se inició sin `--real` | Iniciar con `--real` |
| No llegan muestras UDP | IP del servidor, firewall o red distinta | Revisar `SERVIDOR_IP`, UDP 5005 y 2.4 GHz |
| El teléfono queda `SIN_SEÑAL` o `FUERA` | 5 GHz, aislamiento de clientes, pantalla apagada o MAC no resuelta | Usar 2.4 GHz, desactivar aislamiento, mantener la página abierta |
| Solo detectan 2 de 3 anclas | Umbral alto o ancla mal ubicada | Bajar el umbral o reubicar la ancla |
| El QR vence | Se inició una nueva sesión | Usar el QR nuevo |
| No se genera el QR | Falta `qrcode` o Pillow | `py -m pip install "qrcode[pil]"` |
| El panel no se actualiza | SSE bloqueado o servidor sin datos | Revisar `/salud` y `/api/estado` |

---

## Roadmap

- [x] Simulación end-to-end y panel en vivo.
- [x] QR, página del alumno y reglas de un nombre/dispositivo.
- [x] Firmware de prueba de un ancla.
- [ ] Validar en un aula real que las anclas ven las tramas y a qué tasa.
- [ ] Calibrar los umbrales con el aula y los teléfonos reales.
- [ ] Lista de MACs dinámica por UDP.
- [ ] Ensayo con varios alumnos y métricas de presencia.
- [ ] Versión para aulas grandes con AP dedicado.
