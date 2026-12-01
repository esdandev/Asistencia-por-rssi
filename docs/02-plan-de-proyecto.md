# 02 · Plan de proyecto

> Alcance: adaptar el TFI de localización por RSSI a un registro de asistencia
> por **presencia Wi-Fi**, sin trilateración, con 3 ESP32-C3 y un panel en vivo.
> Este plan asume 5 semanas, un equipo de 3 personas y un piloto de 5 alumnos;
> la versión de 30–40 se escala con un AP/router.

---

## 0. Objetivo y criterio de éxito

**Objetivo general:** construir y evaluar un prototipo que registre la asistencia
de un alumno desde su teléfono y verifique su presencia física en el aula con 3
anclas ESP32-C3 que miden RSSI Wi-Fi.

**MVP:**

1. Un alumno escanea un QR, elige su nombre y confirma.
2. El panel del docente muestra el registro en < 2 s.
3. El sistema clasifica `DENTRO` / `DUDOSO` / `FUERA` en ≤ 5 s.
4. Con 5 alumnos reales y 3 anclas, ≥ 90 % de los que están dentro se
   clasifican `DENTRO` y ≤ 5 % de los que están afuera se clasifican `DENTRO`.
5. Los casos dudosos quedan visibles y justificados (no se inventa una decisión).

**Criterio de “terminado”:** el prototipo funciona con hardware real, el panel es
usable, el informe explica la física y los límites, y los umbrales y las métricas
se pueden reproducir.

---

## 1. Supuestos y restricciones

| Supuesto | Impacto si no se cumple |
|---|---|
| El hotspot AULA es 2.4 GHz | Las anclas no ven las tramas → falsos “fuera” |
| La notebook puede compartir Internet por Ethernet/USB | El hotspot puede quedar sin Internet; no afecta la LAN, sí Funnel |
| Los alumnos usan Android/Chrome o iOS/Safari | El latido y la pantalla encendida son críticos |
| Se puede acceder al aula para calibrar | Los umbrales quedan teóricos |
| Hay 3 puntos con alimentación y ~1 m de altura | Las anclas necesitan USB |
| Hay 5 teléfonos de prueba | El piloto no se puede hacer con simulador solo |

**Fuera de alcance:** posición (x, y), tracking continuo, control de acceso,
biometría, autenticación fuerte, integración con el sistema de la facultad,
app nativa.

> **Red:** el piloto puede usar el hotspot **AULA** o el **Wi-Fi del lugar**. En
> ambos casos se exige 2.4 GHz para el mismo SSID, sin aislamiento de clientes,
> WPA2-PSK, misma LAN y IP estable de la notebook. Si el Wi-Fi del lugar no
> cumple, se usa AULA o un router propio.

---

## 2. Camino crítico

La incógnita que puede tumbar el proyecto:

> **¿El ESP32-C3, conectado al hotspot, ve las tramas del teléfono con suficiente
> tasa y RSSI estable en todo el aula?**

Todo lo demás (web, panel, simulación) ya está resuelto. La **semana 1** es un
spike de radio con go/no-go. No se calibra ni se promete precisión antes de
responder esa pregunta.

```
Semana 1: radio + identidad ──► GO ──► Semana 2: MVP + UDP
        │                                │
        └── NO-GO ──► plan B (app BLE / router con RSSI / simulador)
                                         ▼
                           Semana 3: umbrales + prueba de presencia
                                         ▼
                           Semana 4: piloto 5 (y escala 30–40)
                                         ▼
                           Semana 5: informe + demo + buffer
```

---

## 3. Cronograma

Fechas de ejemplo (hoy: 14/11/2026). Ajustar a la entrega real.

| Semana | Fechas | Foco | Entregable | Puerta |
|---|---|---|---|---|
| 0 | 14–15 nov | Entorno, hotspot AULA, cables | Python, Tailscale, repo, red | — |
| 1 | 16–22 nov | Radio + identidad | Sketch sniffer, tasa/RSSI, ARP→MAC | **G1** |
| 2 | 23–29 nov | MVP | Servidor + página + panel + UDP + lista de MACs | **G2** |
| 3 | 30 nov–6 dic | Umbrales + presencia | `T1/T2/T3`, matriz de confusión | **G3** |
| 4 | 7–13 dic | Piloto | 5 alumnos, métricas, ajustes | **G4** |
| 5 | 14–20 dic | Cierre | Informe, video, demo, datos | **G5** |

### Semana 0 — Preparación (2 días)

- Confirmar el alcance con la cátedra (presencia, no posición).
- Configurar el hotspot **AULA**; verificar 2.4 GHz e IP (`ipconfig`).
- Verificar Python, `qrcode`, Tailscale y el acceso al aula.
- Editar `sim/estudiantes.txt` con nombres de prueba.
- Probar la simulación completa (`docs/03-simulacion-guiada.md`, actos 1–3).

### Semana 1 — Spike de radio e identidad (la más importante)

1. Flashear el sketch en **modo descubrir** en un C3.
2. Conectarlo a AULA; verificar canal 2.4 GHz.
3. Abrir la página del alumno; ver la MAC del teléfono en el monitor Serial.
4. Poner esa MAC en `MAC_OBJETIVO`, modo objetivo, y recibir UDP en la notebook.
5. Medir a 1, 3 y 6 m: muestras/s, RSSI medio, dispersión, pérdida.
6. Repetir con 2 teléfonos y 2 modelos.
7. Verificar `arp -a <IP>` y comparar con la MAC del teléfono.
8. Probar con el hotspot en 5 GHz (debe fallar) y en 2.4 GHz (debe funcionar).
   Si se usa el Wi-Fi del lugar, repetir G1 en esa red antes de elegirla.

**Criterio G1 (go/no-go):**

- [ ] Cada ancla ve ≥ 1 muestra/s del teléfono a 6 m con la página abierta.
- [ ] El RSSI baja con la distancia y no queda pegado.
- [ ] La MAC de ARP coincide con la MAC de las tramas.
- [ ] El teléfono no pierde la asociación al activar el sniffer.
- [ ] Funciona con el teléfono en la mano, no solo sobre la mesa.

Si G1 falla: ejecutar el plan B de la sección 9 y decidir en 48 h.

### Semana 2 — MVP web + UDP + panel

1. Implementar la lista de MACs dinámica: `H` (hola) y `W` (watchlist).
2. Integrar el servidor real (`--real`) con el panel y la página.
3. Probar con 1, 2 y 3 anclas; ver el estado en el panel y las anclas que
   detectan (`k/3`). El `m/3` crudo queda en `/api/estado`.
4. Re-resolver MAC cada 30 s; manejar cambio de IP/MAC.
5. Probar el QR en un teléfono real; firewall; IP del hotspot.
6. Agregar exportación CSV de la sesión (nombre, estado, hora, RSSI, k).
7. Dejar el modo simulación para demos y pruebas de UI.

**Criterio G2:**

- [ ] Un alumno se registra y aparece en el panel en < 2 s.
- [ ] Con 3 anclas, `SIN_SEÑAL` → `VERIFICANDO` → `DENTRO`.
- [ ] Al alejar el teléfono, `DUDOSO`/`FUERA`.
- [ ] Con 1 ancla caída, `DUDOSO` (2/3 anclas con muestras).
- [ ] El QR funciona desde un teléfono en AULA; no desde Funnel.

### Semana 3 — Umbrales y prueba de presencia

1. Calibrar `T1/T2/T3` con 3 teléfonos (protocolo de la arquitectura).
2. Guardar la tabla: adentro/afuera por ancla, umbral, margen.
3. Armar la prueba: 9 puntos dentro, 6 borde, 6 afuera.
4. Medir 60 s por punto; procesar con `k` y estados.
5. Ajustar umbrales y confirmación; elegir la configuración final.
6. Calcular sensibilidad, especificidad, falsos dentro, dudosos y latencia.
7. Documentar los casos raros (sin señal, MAC cambiada, 5 GHz).

**Criterio G3:**

- [ ] Cada ancla tiene un umbral justificado con datos.
- [ ] Sensibilidad ≥ 90 % en los puntos de prueba.
- [ ] Falsos dentro ≤ 5 %.
- [ ] La tasa de `DUDOSO` es manejable (< 20 %) o se justifica.
- [ ] Los umbrales están escritos y versionados.

### Semana 4 — Piloto y escala

> **Clientes del hotspot:** 3 anclas + 5 teléfonos = 8, el límite habitual de
> Windows. Para 6+ alumnos hace falta un AP/router; no es un problema de la app.

1. Ensayo con 3–5 alumnos; corregir usabilidad.
2. Ensayo con 5 alumnos; medir latencia, dudosos, sin señal.
3. Prueba de escala: 40 navegadores simulados para el servidor (no RF).
4. Probar “prestame el teléfono” y QR reenviado; documentar.
5. Congelar el código; no agregar features.

**Criterio G4:**

- [ ] 5 alumnos completan el flujo sin ayuda técnica.
- [ ] ≥ 90 % de los que están dentro terminan `DENTRO` en ≤ 5 s.
- [ ] Los `FUERA` no se convierten en `DENTRO` al mover el teléfono al pasillo.
- [ ] El panel sigue actualizando con 5 registros.
- [ ] Se recolectaron los datos para las tablas del informe.

### Semana 5 — Cierre

- Informe: arquitectura, umbrales, resultados, límites, ética.
- Video de 3–5 min: QR, registro, panel, cambio a fuera, fallback.
- Demo en vivo con plan B si falla la red.
- Limpieza de datos y `tailscale funnel reset`.
- Buffer para imprevistos.

---

## 4. Work packages y roles

| WP | Trabajo | Responsable | Apoyo | Entregable |
|---|---|---|---|---|
| WP1 | Firmware, sniffer, UDP, watchlist | D | M/B | Sketch + firmware estable |
| WP2 | Hotspot AULA, IP, firewall, Tailscale | D | M | Red del aula documentada |
| WP3 | Servidor, UDP, umbrales, votación, CSV | M | D | `sim/servidor.py` productivo |
| WP4 | Panel, página alumno, QR, usabilidad | B | M | UI usable en teléfono |
| WP5 | Calibración, experimentos, métricas | B | D/M | Dataset + tablas |
| WP6 | Informe, video, ética, presentación | Todos | — | Documento final |

Roles sugeridos:

- **D:** hardware, radio, firmware, red.
- **M:** backend, datos, integración.
- **B:** frontend, experimentos, análisis y redacción.

Regla: cada experimento lo ejecuta alguien distinto de quien lo programó.

---

## 5. Experimentos

### E1 · Sniffer y tasa (semana 1)

| Variable | Valor |
|---|---|
| Anclas | 1, 2, 3 |
| Teléfonos | 2 modelos |
| Distancias | 1, 3, 6 m |
| Duración | 60 s por punto |
| Salida | muestras/s, RSSI medio/desvío, pérdida, canal |

Pregunta: ¿la tasa alcanza para una ventana de 9 muestras en < 10 s?

### E2 · Identidad (semana 1–2)

| Caso | Esperado |
|---|---|
| Registro normal | IP → MAC correcta |
| Recarga de página | Mismo `device_id`, mismo nombre |
| Dos nombres, mismo teléfono | Rechazo |
| Dos teléfonos, mismo nombre | Rechazo |
| Cambio de MAC (reconexión) | Re-resolución o `SIN_SEÑAL` visible |
| QR por Funnel | `origen remoto`, `FUERA` |

### E3 · Umbrales (semana 3)

| Variable | Valor |
|---|---|
| Anclas | 3 |
| Teléfonos | 3 |
| Puntos adentro | 3 (cerca/medio/lejos) + grilla 9 |
| Puntos afuera | 3 (pasillo, puerta, detrás de pared) |
| Muestras | 60 s por punto |
| Salida | mediana adentro/afuera, `T_i`, margen |

Pregunta: ¿existe un umbral por ancla que separe adentro de afuera sin solaparse?

### E4 · Presencia (semana 3)

| Zona | Puntos | Duración |
|---|---|---|
| Dentro | 9 (grilla 3×3) | 60 s c/u |
| Borde | 6 (paredes/puerta) | 60 s c/u |
| Afuera | 6 (pasillo, detrás de pared, otra aula) | 60 s c/u |

Configuraciones:

- C1: umbral teórico, sin mediana.
- C2: umbral calibrado.
- C3: mediana + umbral calibrado.
- C4: mediana + confirmación 4 s (3-4 s, final).

Salida: matriz de confusión 3×3, sensibilidad, especificidad, falsos dentro,
dudosos, latencia y cobertura.

### E5 · Carga (semana 4)

| Escenario | Alumnos | Qué se mide |
|---|---|---|
| Piloto | 5 | Usabilidad, errores, latencia |
| Escala de servidor | 40 simulados | Requests/s, memoria, SSE |
| Escala de RF (opcional) | 30–40 | Requiere AP/router y 30–40 teléfonos |

Aclaración: 40 navegadores simulados prueban el servidor, **no** el RF.

### E6 · Ensayo general (semana 4–5)

- Hotspot AULA + 3 anclas + 5 alumnos + panel proyectado.
- Un observador anota: quién quedó dudoso, por qué, cuánto tardó.
- Un “alumno infiltrado” en el pasillo prueba el falso dentro.
- Un “compañero solidario” prueba el préstamo de teléfono.

---

## 6. Métricas

| Métrica | Fórmula | Meta |
|---|---|---|
| Sensibilidad | `TP / (TP + FN)` | ≥ 0,90 |
| Especificidad | `TN / (TN + FP)` | ≥ 0,95 |
| Falsos dentro | `FP / (FP + TN)` | ≤ 0,05 |
| Tasa de dudosos | `DUDOSO / total` | ≤ 0,20 |
| Latencia de confirmación | primer `DENTRO` - registro | ≤ 5 s |
| Cobertura | muestras/s por ancla | ≥ 1 Hz a 6 m |
| Carga | requests/s, CPU, memoria | 5 real; 40 simulado |

Definiciones:

- `TP`: estaba dentro y se clasificó `DENTRO`.
- `FN`: estaba dentro y se clasificó `DUDOSO`/`FUERA`.
- `TN`: estaba afuera y se clasificó `DUDOSO`/`FUERA`.
- `FP`: estaba afuera y se clasificó `DENTRO`.
- `DUDOSO` se reporta aparte; no es acierto ni error grave, pero el docente lo
  resuelve.

**No se mide MAE/RMSE de posición**: el sistema no estima posición. Si se quiere
un anexo comparativo, se puede correr la trilateración del TFI sobre los mismos
datos y mostrar que no mejora la decisión; no es necesario para el MVP.

---

## 7. Riesgos

| Riesgo | Prob. | Impacto | Mitigación | Disparador |
|---|---|---|---|---|
| Hotspot en 5 GHz | Alta | Alto | Forzar 2.4; verificar canal | Todos `SIN_SEÑAL`/`FUERA` |
| Wi-Fi del lugar en 5 GHz, con aislamiento o portal | Media | Alto | Probar G1 en esa red; si falla, AULA/router | Teléfono y anclas no se ven |
| Sniffer no ve tramas de datos | Media | Muy alto | Spike semana 1; plan B | G1 falla |
| Tasa de muestras baja | Media | Alto | Latido 2 Hz; ventana; confirmación | < 1 Hz a 6 m |
| Umbrales solapados (pasillo vs aula) | Media | Alto | Calibrar; umbral conservador; `DUDOSO` | Falsos dentro |
| Pared fina / puerta | Media | Medio | Umbral más alto; verificación visual | Pasillo `DENTRO` |
| MAC privada cambia | Media | Medio | Re-resolver; una sesión; aviso | `SIN_SEÑAL` tras reconexión |
| Pantalla apagada / segundo plano | Alta | Medio | Aviso; wake lock si HTTPS; confirmación corta | Latidos paran |
| RSSI ruidoso / cuerpo | Alta | Medio | Mediana, margen, calibración con persona | `k` inestable |
| Prestamo de teléfono | Media | Medio | Una persona/dispositivo; control visual | Dos nombres mismo equipo |
| Funnel expone el panel | Media | Alto | Clave; no Funnel en QR; reset | URL pública |
| IP del hotspot cambia | Media | Medio | IP reservada; regenerar QR | QR deja de abrir |
| Firewall bloquea | Media | Medio | Reglas TCP/UDP; probar desde teléfono | Página no carga |
| Tiempo insuficiente | Alta | Alto | MVP ya simulado; piloto 5; informe honesto | Semana 3 sin datos |
| Hardware falla | Baja | Medio | C3/cable de repuesto; power bank | Ancla no enciende |
| Interferencia 2.4 GHz | Media | Medio | Canal 1/6/11; 20 MHz; evitar microondas | RSSI inestable |

---

## 8. Presupuesto

| Ítem | Costo estimado | Nota |
|---|---|---|
| Cables USB-C de datos (3–4) | USD 10–15 | Verificar que sean de datos |
| Cargadores/power bank | USD 10–20 | Pueden ser prestados |
| Alargues USB | USD 5–10 | Ubicar las anclas |
| 4.ª ESP32-C3 | USD 5–8 | Opcional |
| Router/AP 2.4 GHz | USD 25–60 | Solo para 30–40; no para el piloto |
| Impresión de QR/póster | USD 3–5 | Opcional |
| **Total piloto** | **USD 20–50** | Sin notebook ni C3, que ya se tienen |

---

## 9. Plan B y decisiones de emergencia

### Si G1 falla (el sniffer no alcanza)

1. Revisar banda/canal/aislamiento.
2. Probar otro hotspot/adaptador.
3. Probar otro core de ESP32/Arduino o ESP-IDF puro.
4. Plan B1: app Android nativa que emita BLE con un UUID por alumno; 3 C3 como
   scanners BLE.
5. Plan B2: router con API de clientes (RSSI por cliente); una sola medida,
   clasificación gruesa.
6. Plan B3: entregar la app + el simulador + una prueba de concepto con 1 ancla
   y datos reales; reportar el resultado negativo.

### Si no hay 30–40 teléfonos

- El piloto es 5; la escala de 30–40 se justifica con un AP y una prueba de
  carga del servidor, aclarando que el RF no se probó a esa escala.
- No prometer 30–40 si no se probó; decirlo en el informe.

### Si el Wi-Fi del lugar no cumple

- Si está en 5 GHz, tiene band steering, aislamiento de clientes, portal cautivo
  o WPA2-Enterprise, **no es viable** con el sketch actual.
- Usá el hotspot AULA (5 alumnos) o un router propio.
- Probalo con G1 (notebook + teléfono + un C3) antes de reflashear las 3 anclas y
  cambiar el QR.

### Si no hay tiempo

- Prioridad 1: flujo completo con 3–5 alumnos y datos reales.
- Prioridad 2: umbrales de 3 anclas y 6 puntos.
- Prioridad 3: métricas de presencia.
- La simulación ya está; el informe puede usar datos reales limitados + simulación
  claramente etiquetada.

### Si el aula no está disponible

- Medir en un pasillo/aula libre con la misma geometría.
- Reportar la diferencia de entorno.
- No mezclar umbrales de un lugar con ensayo de otro.

---

## 10. Entregables

1. **Código**
   - `firmware/sniffer_c3/` (prueba y versión con watchlist).
   - `sim/servidor.py`, `sim/presencia.py`, `sim/estudiantes.txt`.
   - Scripts de calibración/análisis (CSV → tablas → gráficos).
   - Comandos de red y despliegue.
2. **Documentación**
   - Arquitectura, plan, simulación guiada, cambios del informe.
   - README con inicio rápido.
   - Checklist de aula.
3. **Datos**
   - CSV de umbrales por ancla/teléfono/punto.
   - CSV de presencia por punto.
   - Resultados de carga.
   - Dataset anonimizado.
4. **Informe**
   - Capítulo nuevo o documento adaptado (ver `04-cambios-en-el-informe.md`).
   - Figuras: arquitectura, cobertura, RSSI adentro/afuera, matriz de confusión,
     latencia.
5. **Demo**
   - Video de 3–5 min.
   - Guion de demo en vivo con plan B.
6. **Ética**
   - Aviso de privacidad, consentimiento, retención y anonimización.

---

## 11. Definición de terminado

- [ ] G1 documentado con números (tasa, RSSI, distancia).
- [ ] G2 documentado (registro en vivo con 3 anclas).
- [ ] Umbrales `T1/T2/T3` justificados con datos.
- [ ] Matriz de confusión con 21 puntos (9/6/6) o justificación de menos.
- [ ] Sensibilidad ≥ 90 %, falsos dentro ≤ 5 % (o se explica).
- [ ] Piloto con al menos 5 alumnos reales.
- [ ] Panel usable en notebook y teléfono.
- [ ] QR de la red elegida (AULA o Wi-Fi del lugar), no de Funnel.
- [ ] Reglas de un nombre/dispositivo probadas.
- [ ] Caso “QR reenviado” y “prestame el teléfono” documentado.
- [ ] Privacidad y retención escritas.
- [ ] `tailscale funnel reset` y limpieza de datos.
- [ ] Informe, video y demo listos.
- [ ] README reproducible.

---

## 12. Ritmo de trabajo

- **Lunes:** planificación de 30 min; revisar G1/G2.
- **Miércoles:** demo interna de 10 min; solo funciona/no funciona.
- **Viernes:** cierre de semana; actualizar riesgos y datos.
- **Regla:** ningún experimento se valida si no está en un CSV y no se puede
  repetir.
- **Regla:** si una tarea bloquea el camino crítico más de 2 días, se activa el
  plan B; no se sigue insistiendo sin fecha.

---

## 13. Qué decirle a la cátedra

> “El TFI original medía posición con un teléfono que escuchaba 3 balizas BLE.
> Para convertirlo en un registro de asistencia real, invertimos el enlace: las 3
> anclas escuchan el Wi-Fi del teléfono y el alumno solo abre una página. La
> física, la atenuación y el RSSI son las mismas; para la decisión evaluamos la
> trilateración y la descartamos porque el RSSI no da una posición confiable.
> Usamos umbrales calibrados por ancla y una votación 0/1/2/3, que es más simple,
> más robusta y más fácil de auditar. La evaluación es una matriz de confusión,
> no un MAE. El aporte es la arquitectura de identidad, la calibración de umbrales
> y la validación experimental de que el RSSI alcanza para una decisión de
> asistencia, con sus límites explícitos.”

Llevar a la defensa:

- El diagrama de arquitectura.
- La tabla de alternativas y por qué se descartó trilateración.
- La medición de tasa/RSSI de la semana 1.
- La tabla de umbrales.
- La matriz de confusión y la latencia.
- Los casos de fraude que el sistema **no** evita.
- El plan B si el sniffer falla.
