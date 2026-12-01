# 04 · Cómo adaptar el informe del TFI

> Este documento mapea el TFI original (“Localización en interiores mediante
> RSSI”) a la versión de asistencia por presencia. Sirve para no reescribir todo
> y para justificar el cambio ante la cátedra.

---

## 1. El cambio en una frase

El TFI estimaba la posición de **un** teléfono que escuchaba **tres** balizas
BLE. La versión de asistencia usa **tres** anclas que escuchan el Wi-Fi de
**varios** teléfonos, identifica a cada alumno por la sesión web y decide si está
**dentro**, **dudoso** o **fuera** contando cuántas anclas superan un umbral. La
física del RSSI y la calibración se conservan; se descarta la trilateración y se
reemplaza por una votación de presencia.

---

## 2. Nueva hipótesis y objetivos

### Hipótesis

> Con 3 anclas ESP32-C3 y umbrales calibrados por ancla, un hotspot 2.4 GHz y una
> confirmación de 3-4 s, al menos el 90 % de los teléfonos que están
> físicamente dentro del aula se clasifican `DENTRO`, y menos del 5 % de los que
> están afuera se clasifican `DENTRO`. La latencia de confirmación es ≤ 5 s para
> 5 alumnos.

### Objetivo general

Construir y evaluar un prototipo de registro de asistencia que valide la
presencia física del teléfono del alumno mediante RSSI Wi-Fi y 3 anclas
ESP32-C3, sin estimar posición.

### Objetivos específicos

1. Verificar experimentalmente que las anclas ven las tramas del teléfono y a qué
   tasa/RSSI (semana 1).
2. Resolver la identidad alumno ↔ teléfono mediante sesión web, IP y MAC.
3. Calibrar un umbral de presencia por ancla con teléfonos reales en el aula.
4. Implementar mediana, comparación con umbral, votación y confirmación.
5. Construir un panel en vivo y una página de alumno sin instalar apps.
6. Evaluar sensibilidad, especificidad, falsos “dentro”, latencia y carga.
7. Documentar límites, privacidad y casos de fraude que el sistema no evita.

### Pregunta de investigación

> ¿Alcanza el RSSI Wi-Fi medido por 3 anclas de bajo costo para decidir, con
> error aceptable, si el teléfono de un alumno está dentro del aula, y qué
> condiciones de red y calibración son necesarias?

---

## 3. Qué se conserva y qué se cambia

| Bloque del TFI | ¿Se conserva? | Acción |
|---|---|---|
| 1. Fundamentos (dB, dBm, atenuación, SNR, ondas, Friis) | Sí | Dejar; actualizar el ejemplo a Wi-Fi 2.4 GHz. |
| 1.6 Triangulación/trilateración/fingerprinting | Cambia | Explicar las técnicas y justificar por qué se descarta trilateración para la decisión. |
| 1.7 Puntos de referencia | Cambia | Reemplazar por “cuántas anclas detectan”. |
| 2. Problema, contexto, justificación | Cambia | Reemplazar “estimar posición” por “validar presencia para asistencia”. |
| 2. Hipótesis | Cambia | Pasar de MAE ≤ 2 m a sensibilidad/especificidad. |
| 2. Objetivos | Cambia | Agregar identidad, panel, umbrales y carga. |
| 3.1 Alternativas | Cambia | Agregar Wi-Fi promiscuo y descartar BLE desde el navegador. |
| 3.2 Arquitectura | Cambia | Invertir roles; hotspot AULA + 3 anclas + web. |
| 3.3 Investigación vs versión de un mes | Cambia | Nueva tabla de alcance y tiempos. |
| 4. Hardware | Cambia | Las anclas son receptoras; agregar hotspot y notebook. |
| 5. Comunicación entre nodos | Cambia | De BLE advertising a tramas 802.11 + UDP. |
| 6. Software | Cambia | Firmware sniffer, servidor Python, web. |
| 7. Modelo RSSI→distancia | Se conserva como referencia | Explicar el modelo, pero aclarar que no se usa para decidir. |
| 8. Calibración | Cambia | Ahora se calibran umbrales `T_i`, no `A/n`. |
| 9. Filtrado | Sí | Mediana; Kalman opcional. |
| 10. Trilateración | Se conserva como anexo | Mostrar el método y explicar por qué se descartó. |
| 11. Fuentes de error | Sí, ampliar | Agregar 5 GHz, MAC privada, segundo plano, paredes, umbrales. |
| 12. Evaluación | Cambia | Matriz de confusión + latencia; sin MAE. |
| 13. Cronograma | Cambia | Reemplazar por el plan de 5 semanas. |
| 14. Alcance y limitaciones | Cambia | Asistencia, no tracking; identidad no criptográfica. |
| 15. Qué es experimental | Cambia | Sniffer, tasa, identidad, umbrales, falsos dentro. |
| 16. Fuentes | Ampliar | ESP-IDF sniffer, 802.11, Tailscale, MAC randomization. |

---

## 4. Sección por sección: qué escribir

### 4.1 Resumen

En 10 líneas:

- Qué problema resuelve (asistencia y presencia).
- Cómo (QR + 3 anclas + RSSI + umbrales + panel).
- Qué se mide (sensibilidad, falsos dentro, latencia).
- Cuál es el límite (RSSI no es identidad; no impide prestar el teléfono).
- Cuál es el resultado (completar con los datos).

### 4.2 Introducción y problema

- La asistencia manual consume tiempo y se presta a errores.
- El GPS no funciona bajo techo.
- El Wi-Fi ya está en el aula y los teléfonos lo usan.
- La pregunta: ¿el RSSI alcanza para una decisión de presencia?
- Justificación académica: integra las unidades de comunicación, canal,
  atenuación, ruido, dB, SNR y una aplicación real.

### 4.3 Fundamentos

Conservar el material del TFI. Agregar:

- Trama 802.11 y cabecera MAC (Addr2).
- Modo promiscuo y RSSI por trama.
- Por qué 2.4 GHz y por qué el canal importa.
- Por qué el RSSI no es una distancia exacta (multitrayecto, cuerpo, paredes).
- Por qué para la decisión se usa un umbral y no una posición.

### 4.4 Arquitectura

Usar el diagrama de `01-arquitectura.md`. Explicar:

- 3 anclas receptoras + hotspot AULA + notebook.
- El teléfono solo abre una página; no instala nada.
- Identidad: QR → nombre → IP → MAC → anclas.
- Tailscale Funnel solo para el docente; el QR va a la red elegida (AULA o Wi-Fi del lugar).
- Por qué se descartó trilateración.
- Red: hotspot AULA o **Wi-Fi del lugar** si es 2.4 GHz, sin aislamiento,
  WPA2-PSK y misma LAN; si no cumple, AULA o un router propio.

### 4.5 Hardware

| Componente | Rol | Nota |
|---|---|---|
| 3 ESP32-C3 | Sniffer + RSSI + UDP | 2.4 GHz, USB |
| Notebook | Hotspot AULA + servidor + panel | IP del hotspot |
| Router/AP (30–40) | Red del aula | Opcional para 5 |
| Teléfonos | Página + latido | Android recomendado |
| QR | Entrada | Token de sesión |

### 4.6 Comunicación

- Teléfono → hotspot: tramas 802.11 de datos (latido HTTP).
- Anclas: escuchan en modo promiscuo; miden RSSI de la cabecera.
- Ancla → notebook: UDP `A<id>,<mac>,<rssi>,<seq>,<ms>`.
- Notebook → anclas: `W,<macs>` (watchlist) y `H` (hola).
- Notebook → navegador: HTTP + SSE.
- No hay sincronización de relojes.

### 4.7 Modelo, umbrales y calibración

- Explicar el modelo log-distancia como antecedente teórico.
- Aclarar que la decisión **no** usa distancia: usa RSSI mediano vs umbral.
- Protocolo de umbrales: puntos adentro/afuera, 60 s, 3 teléfonos, mediana,
  margen, validación.
- Tabla de resultados por ancla.
- Qué hacer si adentro y afuera se solapan.

### 4.8 Decisión de presencia

- Mediana de 9 muestras.
- `detecta_i = RSSI_i ≥ T_i`.
- `k = suma(detecta_i)`.
- `k=0` fuera, `k=1` dudoso, `k≥2` dentro (tras confirmación).
- Si faltan anclas con muestras → dudoso.
- Confirmación y congelamiento.
- Por qué no trilateración (posición ruidosa, falsos dentro, complejidad).

### 4.9 Evaluación

- Matriz de confusión 3×3.
- Sensibilidad, especificidad, falsos dentro, dudosos.
- Latencia de confirmación.
- Cobertura (muestras/s).
- Carga (5 real; 40 simulado).
- Sin MAE/RMSE de posición; si se incluye, como anexo comparativo.

### 4.10 Resultados

Tablas sugeridas:

1. Semana 1: distancia, muestras/s, RSSI medio, desvío, pérdida.
2. Umbrales: ancla, adentro, afuera, `T_i`, margen.
3. Presencia: punto, zona real, C1/C2/C3/C4, `k`, estado, latencia.
4. Confusión: TP/FP/TN/FN, sensibilidad, especificidad.
5. Carga: alumnos, requests/s, CPU, latencia, pérdidas.
6. Fraude: QR reenviado, remoto, préstamo de teléfono, duplicados.

### 4.11 Discusión

- Qué funcionó y qué no.
- Por qué el RSSI es moderado y no una verdad absoluta.
- El caso de la pared/pasillo.
- La diferencia entre “teléfono dentro” y “persona identificada”.
- La dependencia del hotspot, la banda y la pantalla encendida.
- Qué se haría con más tiempo (4.ª ancla, AP, QR por alumno).

### 4.12 Conclusión

- Responder la pregunta de investigación con números.
- Aportes: arquitectura de identidad, simulación, protocolo, umbrales.
- Limitaciones y trabajo futuro.

---

## 5. Figuras y tablas nuevas

| Figura/tabla | Qué muestra | De dónde sale |
|---|---|---|
| Arquitectura | Teléfono, hotspot, 3 anclas, notebook | `01-arquitectura.md` |
| Secuencia | QR → registro → latido → UDP → panel | Este documento |
| Trama 802.11 | Addr2 y RSSI | Material de redes |
| RSSI adentro/afuera | Distribuciones por ancla | Calibración |
| Umbrales | `T1/T2/T3` y margen | E3 |
| Matriz de confusión | 3×3 | E4 |
| CDF de latencia | Confirmación | E4/E6 |
| Tabla de carga | 5 / 40 | E5 |
| Tabla de fraude | Casos y resultado | E6 |

Opcional: un anexo con la trilateración del TFI y una comparación de por qué no
mejora la decisión.

---

## 6. Ética y privacidad (nuevo)

- Datos: nombre, IP, MAC, RSSI, hora.
- Finalidad: registro de asistencia de la materia.
- Base: consentimiento informado.
- Acceso: solo el docente; panel con clave.
- Retención: hasta cerrar la cursada; luego borrar o anonimizar.
- No se captura el contenido de las tramas ni la navegación.
- Dataset del informe anonimizado (`A1`, `A2`, …).
- La MAC es un identificador pseudónimo; no se publica.
- El sistema no prueba identidad; se informa a los alumnos.
- Ley 25.326 y normas de la UTN.

---

## 7. Qué decir si preguntan “esto ya no es el TFI”

> “Es el mismo TFI, con el enlace invertido y una decisión más simple. La física
> es la misma: RSSI, atenuación, ruido, calibración empírica y análisis de
> errores. Lo que cambia es quién mide (las anclas en vez del teléfono), la
> escala (5 alumnos, con escala a 30–40) y la salida (una decisión de presencia
> en vez de una coordenada). Evaluamos la trilateración y la descartamos porque
> el RSSI no da una posición confiable para este caso; usamos umbrales por ancla
> y votación. El aporte nuevo es la identidad, el panel en vivo y la evaluación
> de clasificación. También somos honestos sobre lo que no puede garantizar: no
> impide que un compañero preste el teléfono.”

Llevar:

- El diagrama de alternativas y la justificación de Wi-Fi.
- La medición de la semana 1 (la incógnita real).
- La tabla de umbrales.
- La matriz de confusión y la latencia.
- Los límites y el plan B.

---

## 8. Checklist de edición del documento

- [ ] Título y resumen actualizados.
- [ ] Hipótesis y objetivos nuevos.
- [ ] Sección de alternativas con Wi-Fi promiscuo.
- [ ] Arquitectura invertida y diagrama.
- [ ] Hardware: anclas receptoras + hotspot AULA + notebook.
- [ ] Red alternativa: Wi-Fi del lugar (2.4 GHz, sin aislamiento, WPA2-PSK) o router.
- [ ] Comunicación: 802.11 + UDP + HTTP/SSE.
- [ ] Modelo log-distancia como antecedente, no como decisión.
- [ ] Umbrales y votación.
- [ ] Evaluación con matriz de confusión y latencia.
- [ ] Resultados con tablas y figuras.
- [ ] Discusión de límites (paredes, pasillo, identidad).
- [ ] Ética y privacidad.
- [ ] Fuentes actualizadas.
- [ ] Anexo con el protocolo UDP y el repositorio.
- [ ] Anexo con la guía de simulación.
- [ ] Datos anonimizados.
- [ ] Video/demo.

---

## 9. Fuentes que conviene agregar

- Espressif, *ESP-IDF Programming Guide — Wi-Fi Sniffer Mode*.
- IEEE 802.11 (cabecera MAC, tramas de datos).
- Android Developers, Wi-Fi MAC randomization.
- Tailscale, Funnel y Serve.
- Web Bluetooth Community Group (estado de scanning; verificar).
- Ley 25.326.
- El TFI v1 y la investigación previa del equipo.

> Verificar las versiones y la fecha de consulta antes de entregar. Las APIs de
> navegadores y de Tailscale cambian.
