# 01 · Arquitectura: asistencia por presencia Wi-Fi

> Versión 3 del TFI. El documento original estimaba una posición (x, y) con tres
> balizas BLE y un teléfono receptor. Esta versión conserva la física del RSSI,
> pero cambia el objetivo y el método: **detectar si el teléfono está presente en
> el aula**, sin trilateración, con tres ESP32-C3 que escuchan su Wi-Fi.

> **Para la prueba actual:** la PC está en **Ethernet 192.168.1.3** y las anclas
> y el teléfono en el **Wi-Fi 2.4 GHz del router**. Seguí el runbook
> [`05-primera-prueba-pc.md`](05-primera-prueba-pc.md). Las secciones que usan el
> hotspot **AULA** (`192.168.137.1`) son una alternativa para una notebook con
> Wi-Fi; no es la red de esta PC.

---

## 0. Resumen ejecutivo

| Decisión | Elección | Por qué |
|---|---|---|
| Aplicación | Registro de asistencia con validación de presencia | Medible, útil y justifica el RSSI. |
| Emisor | Teléfono del alumno (tráfico de la página) | El navegador no puede emitir BLE; el Wi-Fi sí existe. |
| Receptores | 3 ESP32-C3 en modo promiscuo | Miden RSSI sin instalar nada en el alumno. |
| Método | Umbral por ancla + votación (0/1/2/3) | Más simple y robusto que trilaterar con RSSI ruidoso. |
| Salida | `DENTRO` / `DUDOSO` / `FUERA` | Es la decisión que necesita el docente. |
| Red | Hotspot de la notebook, SSID **AULA**, 2.4 GHz | Para 5 alumnos alcanza; 30–40 requiere un AP. |
| Acceso remoto | Tailscale Funnel solo para el panel docente | Funnel oculta la IP del alumno; no va en el QR. |

**Hipótesis:**

> Con 3 anclas calibradas, un hotspot 2.4 GHz de canal fijo y una confirmación de
> 3-4 s, al menos el 90 % de los teléfonos que están dentro del aula se
> clasifican `DENTRO`, y menos del 5 % de los que están afuera se clasifican
> `DENTRO`. La latencia de confirmación es ≤ 5 s para 5 alumnos.

La precisión de posición **no** es una métrica de este proyecto: no se estima
posición.

---

## 1. Problema y alcance

### 1.1 Lo que se conserva del TFI

- La cadena de comunicación: fuente → canal → ruido → receptor → destino.
- Potencia, dBm, atenuación, SNR y longitud de onda.
- El RSSI como medida de la potencia recibida.
- La calibración empírica (ahora de umbrales, no de `A/n`).
- El análisis de errores: multitrayecto, cuerpo, paredes, orientación, modelos de
  teléfono.
- La comparación entre un modelo teórico y uno calibrado.

### 1.2 Lo que cambia

| Aspecto | TFI original | Versión de asistencia |
|---|---|---|
| Rol de las anclas | Emiten BLE | Escuchan Wi-Fi y miden RSSI |
| Rol del teléfono | Escanea BLE y exporta CSV | Abre una página y late cada 500 ms |
| Método | Trilateración | Umbral + votación de anclas |
| Salida | (x, y) y error | `DENTRO` / `DUDOSO` / `FUERA` |
| Escala | 1 teléfono | 5 (prueba), 30–40 (con AP) |
| Tiempo | Ensayo diferido | En vivo |
| Identidad | No existe en el CSV | Sesión + nombre + IP + MAC |
| Métrica | MAE/RMSE | Sensibilidad, falsos “dentro”, latencia |

### 1.3 Por qué no alcanza el diseño BLE original

El diseño original sirve para **un** teléfono que escanea **tres** balizas y
guarda un CSV. Para asistencia habría que lograr que 30 teléfonos escaneen,
manden datos y se identifiquen. En la práctica:

- Un navegador **no puede emitir BLE**.
- Web Bluetooth no ofrece escaneo continuo con RSSI para una página; Safari/iOS
  no lo soporta.
- El RSSI medido por el teléfono no es accesible desde JavaScript en la mayoría
  de los casos.
- La MAC BLE aleatoria del teléfono no se puede leer desde la página.

La solución es invertir el enlace: el teléfono transmite sin saberlo (su tráfico
web) y las anclas escuchan.

### 1.4 Por qué no trilateración

La trilateración es atractiva en el papel, pero para esta aplicación:

- El RSSI tiene 3–6 dB de ruido; las distancias resultantes se equivocan en
  metros.
- Una posición estimada puede caer “dentro” aunque el teléfono esté en el
  pasillo, o “fuera” aunque esté en una esquina del aula.
- Para la asistencia no se necesita una coordenada: se necesita una decisión
  (“¿está o no está?”).
- Un esquema de **umbrales por ancla + votación** es más fácil de calibrar,
  explicar y defender, y falla de forma más predecible.

La trilateración queda como antecedente teórico del TFI y como posible anexo
comparativo, pero **no** se usa en el sistema.

---

## 2. Arquitectura

```
                         Tailscale Funnel (opcional, solo docente)
                                        │
                                        ▼
┌────────────────────┐        ┌─────────────────────────────┐
│ Teléfono del alumno│        │ Notebook                    │
│  navegador         │        │  - hotspot SSID "AULA"      │
│  /a?t=...          │        │  - servidor HTTP/SSE        │
│  latido 2 Hz       │        │  - panel docente            │
└─────────┬──────────┘        │  - UDP 5005                 │
          │ Wi-Fi 2.4 GHz     │  - ARP: IP → MAC            │
          ▼                   │  - votación de presencia    │
┌────────────────────┐        └────────────▲────────────────┘
│ Hotspot "AULA"     │                     │ UDP
│ (notebook)         │        ┌────────────┴────────────┐
│ canal fijo 2.4 GHz │        │ Ancla 1  ESP32-C3       │
└─────────┬──────────┘        │ Ancla 2  ESP32-C3       │
          │ tramas 802.11     │ Ancla 3  ESP32-C3       │
          └──────────────────►│ (modo promiscuo)        │
                               └─────────────────────────┘
```

Las anclas están conectadas al mismo hotspot para mandar UDP al servidor. Al
estar conectadas, su radio queda en el canal del hotspot y el sniffer escucha las
tramas del teléfono en ese canal. No hace falta sincronizar relojes.

### 2.1 Componentes

| Componente | Función | Requisitos |
|---|---|---|
| Notebook | Hotspot, servidor, panel, UDP, ARP, QR | Python 3.10+, IP del hotspot |
| 3 ESP32-C3 | Sniffer Wi-Fi + RSSI + UDP | USB-C, alimentación, 1 m de altura |
| Teléfonos | Página web + latidos | Wi-Fi AULA 2.4 GHz, pantalla encendida |
| QR | Entrada a la página | Token de sesión; IP del hotspot |
| Router/AP (30–40) | Reemplaza el hotspot | 2.4 GHz, canal fijo, 30+ clientes |

---

## 3. Flujo completo

1. El docente arranca el servidor. Se crea un token de sesión y la URL
   `http://<IP-AULA>:8080/a?t=<token>`.
2. El panel muestra el QR.
3. El alumno escanea el QR. Su teléfono debe estar en el Wi-Fi **AULA**.
4. Elige su nombre de la lista y confirma.
5. El servidor recibe el nombre, el token y un `device_id` de `localStorage`.
6. El servidor ve la IP de origen y resuelve la MAC con ARP
   (`arp -a <IP>` en Windows).
7. La página manda un latido cada 500 ms. Cada latido es tráfico del teléfono
   hacia el hotspot; las anclas lo escuchan y miden su RSSI.
8. Cada ancla manda por UDP `A<id>,<mac>,<rssi>,<seq>,<ms>`.
9. El servidor, cada 0,75 s:
   - toma la mediana de las últimas 9 muestras por ancla;
   - compara cada mediana con el umbral `T_i` de esa ancla;
   - cuenta cuántas anclas detectan (`k`);
   - decide `FUERA` / `DUDOSO` / `DENTRO` (con confirmación);
   - publica el estado por SSE.
10. Al confirmar `DENTRO`, la asistencia se congela y el panel la muestra. El
    alumno puede cerrar la página; la asistencia no se pierde.

### 3.1 Presupuesto de tiempo

| Etapa | Valor inicial | Comentario |
|---|---|---|
| Latido | 500 ms (2 Hz) | Primer plano; el navegador lo frena en segundo plano |
| Ventana de mediana | 9 muestras ≈ 4,5 s | Robusta a picos |
| Evaluación | 750 ms | Independiente de la tasa |
| Confirmación | 3-4 s (configurable) | Evita confirmar por un pico |
| Timeout | 8–10 s | Sin muestras → `SIN_SEÑAL` |
| Latencia total | 25–40 s | Depende de la tasa real |

---

## 4. Radio: cómo se obtiene el RSSI

### 4.1 La trama 802.11

```
┌────────┬──────────┬──────────┬──────────┬──────────┬─────────┬─────────┐
│ FC 2B  │ Dur 2B   │ Addr1 6B │ Addr2 6B │ Addr3 6B │ Seq 2B  │ Payload │
└────────┴──────────┴──────────┴──────────┴──────────┴─────────┴─────────┘
                                  ▲
                                  └── Addr2 = transmisor (el teléfono)
```

- `Addr2` es la MAC del teléfono cuando la trama va del alumno al hotspot.
- El RSSI viene en `rx_ctrl.rssi` de la estructura del sniffer.
- El payload va cifrado con WPA2/WPA3, pero **no lo necesitamos**: solo la
  cabecera y la potencia.
- Las tramas del AP hacia el teléfono tienen `Addr2` = AP; se descartan.

### 4.2 Modo promiscuo en el ESP32-C3

El sniffer se habilita con `esp_wifi_set_promiscuous(true)` y un callback. La
documentación de ESP-IDF permite el sniffer en `WIFI_MODE_STA`, es decir, con la
estación conectada al AP. El callback corre en la tarea del driver Wi-Fi: solo
copia la MAC y el RSSI a una cola; el envío UDP se hace en `loop()`.

Puntos críticos:

- El ESP32-C3 es **solo 2.4 GHz**. Si el hotspot está en 5 GHz, no conecta y no
  ve nada. Es la causa número uno de falsos “fuera”.
- El sniffer escucha **un solo canal**. Al estar conectado al AP, queda en el
  canal del AP. No llames a `esp_wifi_set_channel()` si ya estás conectado.
- Usá **20 MHz** y, si hay problemas, forzá **802.11n**. Un hotspot Wi-Fi 6/6E
  en 2.4 GHz puede funcionar, pero hay que probarlo; el C3 no es 802.11ax.
- Desactivá **band steering** y las redes de 5 GHz con el mismo SSID.
- Desactivá el **aislamiento de clientes**: el teléfono tiene que llegar al
  servidor.
- El sniffer degrada el throughput de la estación; nuestro tráfico es mínimo.

> **EXPERIMENTAL:** la combinación Arduino + `esp_wifi_set_promiscuous` +
> estación conectada se verifica en la semana 1. El sketch de
> `firmware/sniffer_c3/` es la prueba mínima. Si la tasa no alcanza, el plan B
> está en la sección 13.

### 4.3 Por qué el teléfono tiene que transmitir

Un teléfono en reposo transmite poco. La página del alumno manda un latido cada
500 ms mientras espera la confirmación. Ese request HTTP genera una trama de
datos del teléfono al AP, que es la que las anclas miden.

- Si el alumno bloquea el teléfono, el navegador pasa a segundo plano y los
  timers se frenan. La presencia se pierde.
- Si el alumno cambia a datos móviles, el request no llega a la IP privada del
  aula. Hay que pedir “Wi-Fi AULA, datos móviles apagados”.
- `navigator.wakeLock` mantiene la pantalla encendida, pero requiere HTTPS o
  `localhost`; sobre `http://192.168.x.x` no está disponible. La página pide
  mantener la pantalla encendida.
- En iOS el segundo plano es más agresivo. El piloto recomendado es
  Android/Chrome; iOS se prueba antes de usarlo en el aula.

### 4.4 Tasa, pérdidas y secuencia

- Cada ancla ve las tramas del teléfono cuando el teléfono transmite. La tasa
  efectiva se mide; no se asume.
- `seq` permite detectar pérdidas de paquetes UDP.
- `millis()` del ancla es solo para depuración; **no** se comparan relojes entre
  anclas. El servidor usa su propio reloj de llegada.
- La ventana de 9 muestras se llena en ~4,5 s a 2 Hz. Si la tasa real es menor,
  la ventana tarda más; se ajusta con la medición.

---

## 5. Capa de datos

### 5.1 Protocolo ancla → servidor (UDP)

Puerto **5005** en la notebook.

```
A<ancla>,<mac>,<rssi>,<seq>,<millis>
A1,aa:bb:cc:dd:ee:ff,-63,42,123456
```

| Campo | Ejemplo | Validación |
|---|---|---|
| `ancla` | `A1` | 1, 2 o 3 |
| `mac` | `aa:bb:cc:dd:ee:ff` | 6 bytes hex, separador `:` |
| `rssi` | `-63` | −100 a 0 dBm |
| `seq` | `42` | entero, para pérdidas |
| `millis` | `123456` | ms del ancla, solo debug |

- Las anclas mandan como máximo 5 Hz por teléfono (200 ms). En la práctica, 2 Hz
  alcanzan.
- 6 alumnos × 2 Hz × 3 anclas = 36 paquetes/s. Para 40 alumnos, 240/s; también
  es trivial.
- El servidor descarta MACs no registradas y valores fuera de rango.
- En modo real, el servidor **no** simula: solo usa UDP.

### 5.2 Lista de MACs (producción)

En la prueba de la semana 1 el sketch usa una `MAC_OBJETIVO` fija. Para el aula:

1. El ancla manda `H,<id>` al servidor al arrancar; el servidor guarda su IP.
2. Cuando un alumno se registra, el servidor resuelve su MAC y manda a cada ancla
   `W,<mac1>,<mac2>,...` por UDP al puerto 5006.
3. El ancla reemplaza su lista y filtra solo esas MACs.
4. Cada 30 s, el servidor re-resuelve la MAC de cada IP y actualiza la lista.

El sketch incluido no implementa todavía el `W`; es el primer trabajo de la
semana 2. La simulación no lo necesita porque genera las muestras directamente.

### 5.3 Filtrado en el servidor

| Regla | Valor inicial | Motivo |
|---|---|---|
| Rango de RSSI | −95 a −20 dBm | Descarta lecturas imposibles |
| Ventana por ancla | 9 muestras | Mediana robusta |
| Muestras mínimas | 3 | Evita mediana con 1–2 valores |
| Validez de un ancla | 3 s | Si no hay muestras recientes, no cuenta |
| Anclas requeridas | 3 | Si falta una, no se confirma `DENTRO` |
| Timeout | 8 s | Sin muestras → `SIN_SEÑAL` |
| Evaluación | 0,75 s | Actualiza el panel |

---

## 6. Identidad: quién es quién

```
QR (token de sesión)
  → página del alumno
  → nombre elegido de la lista
  → device_id en localStorage
  → IP de origen del request
  → MAC resuelta por ARP
  → lista de MACs que las anclas vigilan
  → muestras RSSI
```

| Eslabón | Supuesto | Si falla |
|---|---|---|
| Token | El QR es de la sesión actual | Token vencido → 403; “Nueva sesión” |
| Nombre | El alumno elige el suyo | Un alumno podría elegir otro nombre |
| `device_id` | Es estable en el navegador | Borrar datos/incógnito → nuevo dispositivo |
| IP | El teléfono está en la red del aula (AULA o Wi-Fi del lugar) | Datos móviles/Funnel → no hay MAC local |
| MAC | La asociación Wi-Fi es estable | MAC privada cambia → re-resolver |
| Ancla | Ve las tramas del teléfono | 5 GHz, pantalla apagada, AP aislado → sin señal |

### 6.1 Por qué Funnel rompe la cadena

`tailscale funnel` publica el servicio y actúa como proxy: la notebook ve la
conexión desde `127.0.0.1`, no desde la IP del alumno. Sin IP de la LAN no hay
entrada ARP ni MAC, y las anclas no saben qué teléfono medir.

Por eso:

- **El QR usa la URL del hotspot AULA**, no la de Funnel.
- Un alumno que abra la URL de Funnel queda registrado como `origen: remoto` y
  se clasifica `FUERA` con el motivo “sin MAC en la red del aula” (esto aplica al
  modo real; en simulación se simula siempre para poder probar la UI).
- Funnel sirve para que el docente abra el panel desde su casa o para una demo
  remota, con clave.

### 6.2 MAC privada / aleatorización

Android e iOS usan una MAC privada por red. Durante una sesión suele ser estable,
pero puede cambiar si el alumno se reconecta o cambia la configuración de esa
red. Medidas:

- Pedir que no cambien de red durante la clase.
- Re-resolver la MAC por ARP cada 30 s y actualizar la lista de las anclas.
- Si el alumno queda `SIN_SEÑAL`, el panel lo muestra; puede volver a registrarse
  desde el mismo dispositivo (el servidor reconoce el `device_id` y revincula la
  MAC).
- En el piloto, verificar con 2–3 modelos de teléfono.

### 6.3 Una persona, un dispositivo

- Un nombre no se puede registrar desde dos dispositivos.
- Un dispositivo no puede registrar dos nombres.

Esto evita duplicados accidentales y encarece el “prestame el teléfono”, pero no
lo impide criptográficamente. La sección 12 lo discute sin adornos.

---

## 7. Detección de presencia

### 7.1 La idea

Cada ancla responde una pregunta binaria:

> ¿El RSSI mediano de este teléfono supera mi umbral `T_i`?

El servidor cuenta cuántas anclas responden “sí” (`k`). No hay distancias, ni
circunferencias, ni posición.

```
RSSI_i = mediana(últimas 9 muestras del ancla i)
detecta_i = RSSI_i >= T_i
k = detecta_1 + detecta_2 + detecta_3
```

### 7.2 Regla de decisión

Con las 3 anclas con muestras recientes:

| `k` | Decisión | Significado |
|---|---|---|
| 3 | `DENTRO` (tras confirmación) | Las 3 anclas ven el teléfono con fuerza |
| 2 | `DENTRO` (tras confirmación) | Dos anclas lo ven; la tercera puede estar bloqueada |
| 1 | `DUDOSO` | Solo una lo ve; puede estar en la puerta/pasillo |
| 0 | `FUERA` | Ninguna lo ve |

Si falta alguna ancla con muestras (menos de 3), la decisión es `DUDOSO`: no se
confirma `DENTRO` con evidencia incompleta. Si no hay muestras, `SIN_SEÑAL`.

### 7.3 Confirmación y congelamiento

- `k ≥ 2` durante `T_c` segundos continuos → `DENTRO`.
- `T_c = 4 s` (3-4 s; ajustable con `--confirmar`).
- Al confirmar, la asistencia se **congela**: el servidor no vuelve a evaluar a
  ese alumno. Si cierra la página, se va o apaga el teléfono, la asistencia no se
  revierte.
- Es un registro de presencia en la ventana de asistencia, no un tracker
  continuo.
- En la simulación, los botones `aula/borde/fuera` desconfirman para mostrar la
  reclasificación.

### 7.4 Estados

| Estado | Condición | Mensaje al alumno |
|---|---|---|
| `SIN_SEÑAL` | Sin muestras recientes (< 8 s) y sin confirmar | “Esperando señal” |
| `VERIFICANDO` | `k ≥ 2`, falta el tiempo de confirmación | “Verificando presencia” |
| `DENTRO` | `k ≥ 2` + `T_c` continuos; queda confirmado | “Presencia confirmada” |
| `DUDOSO` | `k = 1`, o menos de 3 anclas con muestras | “Presencia dudosa, acercate al centro” |
| `FUERA` | `k = 0` con las 3 anclas con muestras | “No se detecta dentro del aula” |

### 7.5 Umbrales y calibración

El umbral `T_i` es el valor de RSSI que separa “adentro” de “afuera” para esa
ancla. No se copia de una tabla: se mide en el aula.

Procedimiento:

1. Elegí 3 puntos dentro (cerca, medio, lejos) y 3 afuera (pasillo, puerta,
   detrás de una pared), con las anclas en su posición definitiva.
2. En cada punto, 60 s con el teléfono en la mano y la página abierta.
3. Para cada ancla, anotá la mediana y el desvío dentro y afuera.
4. Elegí `T_i` entre el **mayor RSSI afuera** y el **menor RSSI adentro**. Si hay
   solapamiento, elegí un valor conservador (más cerca del afuera) y aceptá más
   `DUDOSO`; no inventes un “dentro” dudoso.
5. Dejá un margen de 3–6 dB entre el umbral y los valores típicos.
6. Repetí con 2–3 modelos de teléfono y usá el peor caso o un promedio.
7. Validá con la grilla de 9 puntos dentro / 6 borde / 6 afuera.

Ejemplo de tabla para completar:

| Ancla | Mediana adentro (dBm) | Mediana afuera (dBm) | Umbral `T_i` | Margen |
|---|---|---|---|---|
| A1 | | | | |
| A2 | | | | |
| A3 | | | | |

> **EXPERIMENTAL:** los valores `-70 dBm` del simulador son placeholders. No
> valen para tu aula. La calibración real es la que decide el proyecto.

### 7.6 Geometría

- Las 3 anclas no deben estar alineadas; un triángulo alrededor de la zona de
  alumnos es lo recomendado.
- Altura ~1 m, lejos de metal, antena vertical.
- No las pongas detrás de una columna o dentro de una carcasa metálica.
- Para 30–40 alumnos, una 4.ª ancla es opcional; con 3 y umbrales bien elegidos
  alcanza para la decisión.
- La zona de cobertura es el aula; no hace falta cubrir el pasillo. Cuanto más
  cerca del borde esté un teléfono, más probable es `DUDOSO`.

### 7.7 Por qué votar y no trilaterar

- Un teléfono en el pasillo, cerca de una pared, puede ser visto por 1–2 anclas.
  Con `k=2` y umbrales conservadores, se clasifica `DENTRO`; por eso el umbral se
  calibra para que el pasillo quede por debajo. Si el pasillo y el aula se
  solapan, el sistema no puede distinguirlos solo con RSSI; se marca `DUDOSO`.
- Un teléfono dentro, con el cuerpo del alumno bloqueando un ancla, puede ser
  visto por 2; con `k≥2` se confirma. Requerir 3/3 sería más estricto pero
  produciría más falsos “dudoso”.
- La votación no promete una posición; promete una decisión con evidencia
  explícita (cuántas anclas ven el teléfono). Es más honesto y más fácil de
  auditar.

---

## 8. Panel y página del alumno

### 8.1 Panel docente

- Vista de proyección: contador de alumnos dentro, barra con un segmento por
  banco, tarjetas de pendientes con progreso y anclas que detectan (`k/3`), muro
  de ya registrados y contador de sin escanear.
- QR grande de la sesión (imagen real de `/qr.png`, ampliable a pantalla
  completa), URL del alumno y aviso de Wi-Fi. “Nueva sesión” invalida el QR anterior.
- En simulación se muestra una franja de advertencia y la barra de simulación al
  pie. En modo real no se simula; si no llegaron muestras UDP, el panel avisa.
- El panel se actualiza por SSE; además hay un polling de respaldo cada 5 s.
- La vista de proyección **no muestra MAC, RSSI ni `m/3`**. Para calibración o
  diagnóstico, `/api/estado` en la misma sesión del docente devuelve `mac`,
  `rssi`, `detecta`, `anclas_muestras`, `anclas_ok`, `progreso` y `restante`;
  `arp -a` resuelve la MAC del teléfono.

### 8.2 Página del alumno

- Lista de nombres buscable; se elige con un toque y se confirma con un botón
  grande. Sin teclado obligatorio.
- Estado: verificando (anillo con cuenta regresiva), confirmada con comprobante,
  dudosa, fuera y esperando señal.
- Latido cada 500 ms después del registro.
- Aviso de mantener la pantalla encendida y el Wi-Fi AULA.
- Aviso de privacidad.
- Si el `device_id` ya está registrado, al recargar muestra el estado.
- Al confirmar `DENTRO`, puede cerrar la página.
- Si el docente inicia una nueva sesión, la página avisa que el QR cambió.

### 8.3 Endpoints

| Método | Ruta | Quién | Función |
|---|---|---|---|
| GET | `/` | Docente (clave) | Panel |
| GET | `/a?t=<token>` | Alumno | Página de asistencia |
| GET | `/qr.png` | Docente | QR de la URL del alumno |
| GET | `/eventos` | Docente | SSE |
| GET | `/api/estado?device=` | Alumno | Estado de su registro |
| GET | `/api/estado` | Docente | Snapshot completo |
| POST | `/api/asistencia` | Alumno | Registrar nombre + dispositivo |
| POST | `/api/latido?device=` | Alumno | Latido / tráfico para el sniffer |
| POST | `/api/mover` | Docente (demo) | Mueve al alumno virtual |
| POST | `/api/nueva-sesion` | Docente | Nuevo token y QR |
| GET | `/salud` | Público | Health check |

`/api/estado` (docente) agrega `lista` con todos los nombres del curso y, por
alumno, `progreso` y `restante`. El estado público del alumno también incluye
`progreso` y `restante`.

---

## 9. Red: hotspot AULA o Wi-Fi del lugar

### 9.1 Para 5 alumnos (prueba)

- Windows: Configuración → Red e Internet → Punto de acceso móvil.
- SSID: **AULA**; clave WPA2.
- Compartir Internet desde Ethernet/USB (no la misma Wi-Fi).
- Forzar **2.4 GHz** si el adaptador lo permite; si no, verificar con
  `WiFi.channel()` en el C3 y con la lista de clientes.
- **Contá los clientes:** 3 anclas + 5 teléfonos = 8, el límite habitual del
  hotspot de Windows. Para 6+ alumnos, usá un AP/router.
- La IP del hotspot suele ser `192.168.137.1`; verificá con `ipconfig`.
- Arrancá el servidor con `--ip 192.168.137.1` (o la IP que corresponda).
- Firewall: TCP 8080 y UDP 5005.

### 9.2 Wi-Fi del lugar (opcional)

Si en vez del hotspot AULA te conectás al Wi-Fi del aula/edificio, **el código es
el mismo**; cambian la IP, el SSID del firmware, el QR y el firewall:

| Qué | Cómo |
|---|---|
| IP del QR | `ipconfig` → IP de la notebook en esa red; `--ip <IP-LUGAR>` |
| SSID en la UI | `--ssid "WIFI-LUGAR"` (solo cambia los textos del panel/página) |
| Firmware | `WIFI_SSID`, `WIFI_PASS` y `SERVIDOR_IP` en las 3 anclas; reflashear |
| Firewall | TCP 8080 y UDP 5005 en la notebook |
| QR | regenerarlo con la IP del lugar, no con Funnel |

**Requisitos (si uno falla, no es viable):**

| Requisito | Por qué |
|---|---|
| **2.4 GHz** para el mismo SSID | Si el teléfono se asocia en 5 GHz y las anclas en 2.4, las anclas no ven su tráfico. |
| **Sin band steering** | El AP no debe empujar al teléfono a 5 GHz. |
| **Sin aislamiento de clientes** | El teléfono y las anclas tienen que llegar a la notebook (HTTP/UDP). Si la notebook va por Ethernet y el AP solo aísla wireless-to-wireless, puede funcionar; probalo. |
| **WPA2-PSK** | El sketch no implementa 802.1X/WPA2-Enterprise (eduroam) ni portal cautivo; para eduroam habría que agregar `esp_wpa2`. |
| **Misma LAN/L2** | ARP debe resolver la MAC del teléfono; si hay VLAN/guest, no. |
| **IP estable** | Si cambia la IP de la notebook, cambia el QR y `SERVIDOR_IP`. |

**Prueba de 10 minutos antes de comprometerte:**

1. Conectá la notebook al Wi-Fi del lugar; `ipconfig`; anotá la IP.
2. Conectá un teléfono al mismo SSID; `ping <IP>`; abrí
   `http://<IP>:8080/salud`.
3. Conectá un C3 al mismo SSID; en el Serial debe decir `IP ... canal ...` y el
   servidor debe recibir UDP.
4. `arp -a <IP-del-teléfono>` debe devolver la MAC del teléfono.
5. Verificá que el teléfono esté en **2.4 GHz** (no 5 GHz). Desde el panel del
   router o desde la app de Wi-Fi del teléfono.
6. Si todo pasa, arrancá:
   ```powershell
   python sim\servidor.py --real --ip <IP-LUGAR> --ssid "WIFI-LUGAR" --clave demo
   ```
   y reflasheá las 3 anclas con `SERVIDOR_IP "<IP-LUGAR>"`.

Si el teléfono está en 5 GHz, el AP aísla clientes, hay portal cautivo o es
WPA2-Enterprise, **no sigas**: usá el hotspot AULA o un router/AP propio.

> En el resto del documento, `<IP-AULA>` significa la IP de la notebook en la red
> que elijas: el hotspot AULA o el Wi-Fi del lugar.

### 9.3 Para 30–40 alumnos

- El hotspot de Windows suele limitar a ~8 clientes.
- Usá un **router/AP 2.4 GHz** con canal fijo (1/6/11), 20 MHz, 802.11n,
  aislamiento de clientes off, DHCP para 40+.
- La notebook puede ir por Ethernet; el AP es la red AULA.
- El QR usa la IP de la notebook en esa red (no la de Tailscale).
- La aplicación no cambia; solo la infraestructura.

### 9.4 Configuración del AP

- SSID AULA, WPA2.
- 2.4 GHz solamente, canal fijo 1/6/11, 20 MHz.
- 802.11n; si es Wi-Fi 6, probar y, si hay problemas, desactivar ax/OFDMA.
- Aislamiento de clientes off.
- Band steering off, sin SSID de 5 GHz duplicado.
- DHCP pool ≥ 60, lease ≥ 2 h.
- IP reservada para la notebook.
- Sin guest network ni portal captive.

### 9.5 Firewall de Windows

```powershell
New-NetFirewallRule -DisplayName "Asistencia TCP 8080" -Direction Inbound `
  -Protocol TCP -LocalPort 8080 -Action Allow -Profile Private
New-NetFirewallRule -DisplayName "Asistencia UDP 5005" -Direction Inbound `
  -Protocol UDP -LocalPort 5005 -Action Allow -Profile Private
```

Si la red del hotspot queda como “Pública”, cambiá el perfil a Privada o agregá
el perfil Público temporalmente. No dejes la regla “Any” después de la clase.

### 9.6 Tailscale Funnel (solo docente)

```powershell
tailscale funnel --bg 8080
tailscale funnel status
tailscale funnel reset
```

- Requiere Funnel habilitado en la consola y Internet en la notebook.
- El panel se abre con `?clave=...`; sin clave, cualquiera con la URL ve nombres.
- La página del alumno por Funnel se registra como remota y queda `FUERA`; no la
  pongas en el QR.
- Si solo necesitás verlo desde tus dispositivos, `tailscale serve --bg 8080`
  (solo tailnet) es más seguro que Funnel.
- Los alumnos no necesitan Tailscale: están en la red del aula (AULA o Wi-Fi del lugar).

### 9.7 QR

- Contenido: `http://<IP-AULA>:8080/a?t=<token>`.
- Se genera en el servidor y se muestra en el panel.
- Vale para la sesión; “Nueva sesión” genera uno nuevo.
- Si la IP del hotspot cambia, el QR viejo deja de funcionar. Usá IP reservada.
- Para más seguridad, rotarlo cada 60 s (mejora futura).

---

## 10. Capacidad

| Escenario | Alumnos | Red | Nota |
|---|---|---|---|
| Simulación | 40 virtuales | — | Prueba la app, no el RF |
| Piloto | 5 | Hotspot AULA | 3 anclas + 5 teléfonos = 8 clientes |
| Clase | 30–40 | Router/AP 2.4 GHz | Requiere AP; el hotspot no alcanza |

- 6 alumnos × 2 Hz = 12 requests/s; 40 × 2 = 80 requests/s. El servidor de hilos
  lo maneja para una clase.
- Las anclas generan 36–240 paquetes UDP/s; trivial.
- El panel es una conexión SSE; el polling de respaldo es 1 request/5 s.
- Si se quiere 100+ alumnos o 5 Hz, conviene un WebSocket y ASGI. Para el TFI no
  hace falta.

---

## 11. Anti-fraude: qué frena y qué no

| Ataque | Qué pasa | Mitigación |
|---|---|---|
| Mandar el QR a alguien que está afuera | Su teléfono está afuera; las anclas lo ven débil → `FUERA` | Es el caso que el sistema detecta |
| Abrir el QR desde su casa | La URL de AULA no es alcanzable; si usa Funnel, queda `remoto` → `FUERA` | No poner Funnel en el QR |
| Un compañero de adentro registra al ausente | El teléfono del compañero está adentro; el nombre del ausente figura `DENTRO` | Un dispositivo = un nombre (el compañero pierde su propio registro); control visual |
| Dos nombres desde el mismo teléfono | El servidor rechaza el segundo | Regla `device_id` único |
| Dos teléfonos con el mismo nombre | El servidor rechaza el segundo | Regla nombre único |
| Foto del QR usada después | Si la sesión sigue abierta, funciona | “Nueva sesión” al cerrar; rotación de token |
| MAC spoofing | Un dispositivo puede imitar la MAC del ausente | Requiere root/PC; fuera del modelo; control visual |
| Apagar/bloquear el teléfono | Si no confirmó, deja de transmitir → `SIN_SEÑAL`/`FUERA`; si confirmó, la asistencia queda | Pedir pantalla encendida durante la verificación |
| Desconectar un ancla | Quedan 2/3 → `DUDOSO` | La tarjeta muestra 2/3 anclas; el motivo exacto queda en `/api/estado` |
| Inyectar UDP / suplantar un ancla | Un alumno con PC en la LAN podría mandar RSSI falsos | El sistema no autentica las anclas; red controlada; a futuro, secreto compartido |
| Jamming | Se cae el Wi-Fi | Fuera de alcance |

**Conclusión honesta:** el sistema verifica **presencia física del teléfono**, no
identidad criptográfica de la persona. Un alumno puede prestar su teléfono a un
compañero; el sistema lo encarece y deja evidencia (un nombre por dispositivo,
MAC, hora, RSSI), pero no lo impide. Es una herramienta de apoyo, no un examen.

Mejoras posibles: QR/token por alumno, credencial del alumno, app nativa que firme
el latido, verificación visual de los `DUDOSO`.

---

## 12. Privacidad y seguridad

| Dato | Uso | Retención |
|---|---|---|
| Nombre | Registro de asistencia | Hasta cerrar la cursada |
| `device_id` | Evitar duplicados | Se puede borrar al cerrar la sesión |
| IP | Resolver MAC en la LAN | No se publica |
| MAC | Identificar las tramas del teléfono | Se puede hashear/anonimizar |
| RSSI | Decisión de presencia | Se puede guardar sin nombre para el informe |
| Timestamp | Registro | Igual que la asistencia |

- Avisar qué se mide y para qué (la página lo dice).
- No capturar payloads ni navegación; el sniffer solo usa cabecera y RSSI.
- No publicar el dataset con nombres; usar `A1`, `A2`, … en el informe.
- El panel va con clave; no exponerlo sin clave en Funnel.
- Al terminar: `tailscale funnel reset`, borrar registros, apagar el servidor.
- La MAC es un identificador pseudónimo; tratala como dato personal.
- Consentimiento informado si el ensayo se publica o se usa fuera del aula.
- Ley 25.326 (Argentina) y normas de la UTN: finalidad, acceso y retención.

---

## 13. Límites y planes B

| Límite | Efecto | Mitigación |
|---|---|---|
| RSSI ruidoso | ±3–6 dB | Mediana, ventana, umbral conservador |
| Multitrayecto | Picos y valles | Mediana; no prometer precisión fina |
| Cuerpo humano | 3–10 dB de atenuación | Calibrar con una persona; margen |
| Paredes | Atenúan distinto | Umbral conservador; `DUDOSO` cerca del borde |
| Anisotropía | Cambia con la orientación | Misma altura/orientación; margen |
| Modelos de teléfono | Potencia y antena distintas | Calibrar con 3 modelos; peor caso |
| 5 GHz | El C3 no ve nada | Forzar 2.4 GHz |
| MAC privada | Puede cambiar | Re-resolver; una sesión estable |
| Navegador en segundo plano | Deja de latir | Pantalla encendida; confirmación corta |
| Hotspot Windows | ~8 clientes | Router para 30–40 |
| Identidad | No es criptográfica | Reglas + control visual; QR por alumno |
| Pared fina / puerta | Un teléfono del pasillo puede ser `DENTRO` | Umbral más alto; `DUDOSO`; verificar visualmente |

### Plan B si el sniffer no alcanza

El **go/no-go** de la semana 1 es: con el teléfono en la página, a 6 m, cada
ancla ve al menos 1 muestra/s. Si no:

1. Revisar banda y canal (la causa más común).
2. Forzar 802.11n/20 MHz y desactivar ax/OFDMA.
3. Acercar las anclas o cambiar su orientación.
4. Probar otro hotspot/adaptador.
5. Plan B de radio: app Android nativa que emita BLE con un UUID por alumno y 3
   C3 como scanners BLE.
6. Plan C: router con API de clientes que reporte RSSI por cliente; una sola
   medida, clasificación gruesa cerca/lejos.
7. Plan D: usar el simulador para la app y presentar el sniffer como prueba de
   concepto con 1 ancla y datos reales.

Un resultado negativo bien medido también es válido para el informe.

---

## 14. Calibración de umbrales

### 14.1 Protocolo

1. Misma aula, mismas anclas, misma altura (~1 m), misma orientación.
2. Puntos adentro: cerca (1 m), medio (3 m), lejos (5–6 m) de cada ancla; y una
   grilla de 9 puntos.
3. Puntos afuera: pasillo, puerta, detrás de una pared.
4. 60 s por punto con el teléfono en la mano y la página abierta.
5. Para cada ancla: mediana y desvío adentro/afuera.
6. Elegir `T_i` entre el mayor afuera y el menor adentro; margen 3–6 dB.
7. Validar con 2–3 teléfonos; usar el peor caso.
8. Probar 6 puntos de borde/puerta para ver cuántos quedan `DUDOSO`.

### 14.2 Tabla de resultados

| Ancla | Adentro mín. | Adentro mediana | Afuera máx. | Afuera mediana | `T_i` | Margen |
|---|---|---|---|---|---|---|
| A1 | | | | | | |
| A2 | | | | | | |
| A3 | | | | | | |

### 14.3 Ajuste de la decisión

- Si hay muchos falsos `DENTRO` desde el pasillo: subir `T_i` o exigir 3/3.
- Si hay muchos `DUDOSO` adentro: bajar `T_i` o aceptar 2/3.
- Si hay muchos `FUERA` adentro: revisar 5 GHz, pantalla, MAC o ubicación de
  anclas.
- Registrar la configuración exacta (aula, anclas, teléfonos, umbrales).

### 14.4 Cuándo recalibrar

- Cambia el aula, los muebles o la posición de las anclas.
- Cambia el hotspot, el canal o el ancho de banda.
- Se usa un modelo de teléfono muy distinto.
- Cambia la altura de las anclas.
- El ensayo con alumnos muestra muchos errores.

---

## 15. Lista de materiales

| Ítem | Cant. | Estado | Nota |
|---|---|---|---|
| ESP32-C3 SuperMini | 3 (+1 opcional) | Ya disponible | Anclas |
| Cables USB-C de datos | 3–4 | Comprar/verificar | Uno solo de carga no sirve |
| Cargadores USB o power bank | 3 | Comprar/verificar | Alimentación estable |
| Notebook | 1 | Ya disponible | Hotspot, servidor, panel, Tailscale |
| Router/AP 2.4 GHz | 0–1 | Solo para 30–40 | Para 5 no es necesario |
| Teléfonos de prueba | 5 | Prestados | Android recomendado |
| Cinta métrica | 1 | Ya disponible | Calibración |
| Soportes/trípodes | 3 | Casero | Misma altura; no metal |
| Alargues USB | 3 | Comprar | Ubicar las anclas |
| Cinta/marcadores | — | Comprar | Marcar puntos |

Costo estimado para el piloto: **USD 20–50** (cables/cargadores); el router es
opcional para 30–40.

---

## 16. Checklist de despliegue

### Antes

- [ ] Hotspot **AULA** encendido, 2.4 GHz, canal fijo si se puede.
- [ ] IP del hotspot anotada (`ipconfig`), por ejemplo `192.168.137.1`.
- [ ] Firewall TCP 8080 y UDP 5005.
- [ ] 3 anclas conectadas a AULA, mismo canal, `ANCLA_ID` 1/2/3.
- [ ] `python sim\servidor.py --real --ip <IP-AULA> --clave <clave>`.
- [ ] Panel abierto; QR con la IP de la red elegida (AULA o lugar), no Funnel.
- [ ] Lista de nombres actualizada.
- [ ] Prueba con 2 teléfonos: registro, estado, `DENTRO`, `FUERA`.

### Durante

- [ ] Pedir Wi-Fi AULA, datos móviles apagados, pantalla encendida.
- [ ] Mostrar el panel.
- [ ] Los alumnos escanean y confirman; esperar 3-4 s.
- [ ] Revisar los `DUDOSO`: acercarse al centro o verificar visualmente.
- [ ] Revisar los `SIN_SEÑAL`: 5 GHz, pantalla apagada, MAC.
- [ ] No cerrar la sesión hasta terminar.

### Después

- [ ] Anotar/exportar la lista.
- [ ] “Nueva sesión” o apagar el servidor.
- [ ] `tailscale funnel reset` si se usó.
- [ ] Borrar nombres/MACs si no se necesitan.
- [ ] Guardar los umbrales y las métricas para el informe.

---

## 17. Referencias

- Material de cátedra GRIAL, UTN FRT, Comunicación de Datos (unidades 5–9).
- Documento TFI v1: “Localización en interiores mediante RSSI”.
- Espressif, *ESP-IDF Programming Guide — Wi-Fi Sniffer Mode*:
  `esp_wifi_set_promiscuous`, `esp_wifi_set_promiscuous_filter`,
  `wifi_promiscuous_pkt_t`, `rx_ctrl.rssi`.
- IEEE 802.11: cabecera MAC, tramas de datos, canales 2.4 GHz.
- Android Developers: Wi-Fi MAC randomization / private Wi-Fi address.
- Tailscale: `tailscale funnel`, `tailscale serve`.
- Web Bluetooth Community Group: estado de Web Bluetooth Scanning (verificar).
- Rappaport, *Wireless Communications: Principles and Practice*.
- Ley 25.326 de Protección de Datos Personales (Argentina).

> Verificar versiones y fechas antes de la entrega. La tecnología de navegadores
> y de Tailscale cambia rápido.
