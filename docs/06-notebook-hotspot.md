# 06 · Servidor en la notebook con hotspot (facultad)

> Cambio de escenario: en vez de esta PC por Ethernet (`192.168.1.3`) con el
> Wi-Fi de la casa (`Personal-288`), el servidor corre en una **notebook** que
> recibe Internet del **celular por cable USB** y publica un **hotspot Wi-Fi
> 2.4 GHz** para las 3 anclas y los teléfonos de los alumnos.

```
Celular ──USB (tethering)── Notebook
                              ├── servidor 192.168.137.1:8080
                              ├── hotspot Wi-Fi 2.4 GHz
                              │     ├── ESP32-C3 ancla 1
                              │     ├── ESP32-C3 ancla 2
                              │     ├── ESP32-C3 ancla 3
                              │     └── teléfonos de los alumnos
                              └── Internet (opcional, Tailscale Funnel)
```

Lo que cambia respecto de [`05-primera-prueba-pc.md`](05-primera-prueba-pc.md):

| Qué | Casa (PC) | Facultad (notebook) |
|---|---|---|
| IP del servidor | `192.168.1.3` | `192.168.137.1` (hotspot de Windows) |
| Red de anclas y alumnos | Wi-Fi del router `Personal-288` | hotspot de la notebook |
| Internet | Ethernet del router | celular por USB |
| Anclas | `SERVIDOR_IP "192.168.1.3"` | `SERVIDOR_IP "192.168.137.1"` |
| Límite de clientes | router (~30) | **8 en Windows** (3 anclas + 5 teléfonos) |

`192.168.137.1` es la IP que Windows le da al adaptador del hotspot (ICS). Si
en tu notebook es otra, usá la que muestre `ipconfig`.

---

## 0. Antes de salir (recomendado)

Si vas a usar siempre el mismo nombre y clave de hotspot, conviene dejar las
anclas ya flasheadas antes de ir:

1. Elegí el SSID y la clave del hotspot (mínimo 8 caracteres).
2. Verificá en la notebook:

   ```powershell
   Get-NetAdapter | Select-Object Name,InterfaceDescription,Status
   ```

   Tiene que haber un adaptador **Wi-Fi**. Sin Wi-Fi no hay hotspot.
3. Activá el hotspot (paso 2) y mirá la IP con `ipconfig`. Si es
   `192.168.137.1`, flasheá las 3 anclas en casa con ese `SERVIDOR_IP`.
4. En la facultad solo prendés el hotspot y arrancás el servidor.

Si la IP del hotspot no es `192.168.137.1`, flasheá allá con la IP real.

---

## 1. Internet desde el celular por USB

1. Conectá el celular a la notebook con un cable **de datos**.
2. En el celular: **Ajustes → Red e Internet → Zona Wi-Fi y anclaje → Anclaje
   a red por USB** (Android). En iPhone: **Compartir Internet** por USB.
3. En la notebook aparece una conexión nueva (Ethernet/NDIS). Comprobá:

   ```powershell
   ipconfig
   ```

   Tiene que haber una conexión con IP y puerta de enlace (por ejemplo
   `192.168.42.x`). Esa es la salida a Internet; **no** es la IP del servidor.

> El servidor escucha en todas las interfaces, pero el **QR y las anclas**
> tienen que apuntar a la IP del hotspot (`192.168.137.1`), no a la del
> tethering. Es el error más común.

---

## 2. Hotspot 2.4 GHz

Windows 10/11: **Configuración → Red e Internet → Zona de conexión móvil**
(Mobile hotspot).

1. **Editar** → nombre de red y contraseña. Ejemplo:
   - SSID: `TFI-ASISTENCIA`
   - Clave: `asistencia2026`
2. **Compartir mi conexión de Internet desde**: la conexión del celular
   (tethering).
3. **Banda de red: 2.4 GHz** ← obligatorio. Si queda en “Cualquiera” o en
   5 GHz, las anclas ESP32-C3 **no ven la red**.
4. Desactivá “Apagar automáticamente la zona de conexión móvil cuando no haya
   dispositivos conectados”.
5. Activá el hotspot.

> La opción de banda aparece solo si el adaptador Wi-Fi la soporta (Windows 11).
> Si no aparece, o el adaptador es 5 GHz-only, el hotspot no sirve para las
> anclas: usá un router/AP 2.4 GHz. Para comprobarlo, flasheá
> [`firmware/wifi_scan/wifi_scan.ino`](../firmware/wifi_scan/wifi_scan.ino) en un
> C3 y mirá si aparece `TFI-ASISTENCIA` en la lista (canal 1–13).

### IP del hotspot

```powershell
ipconfig
```

Buscá el adaptador del hotspot (suele decir “Conexión de área local*” o
“Wi-Fi Direct”) y anotá su IPv4. Normalmente:

```
192.168.137.1
```

---

## 3. Firewall

En PowerShell **como administrador** (una sola vez por notebook):

```powershell
New-NetFirewallRule -DisplayName "Asistencia TCP 8080" -Direction Inbound `
  -Protocol TCP -LocalPort 8080 -Action Allow -Profile Any

New-NetFirewallRule -DisplayName "Asistencia UDP 5005" -Direction Inbound `
  -Protocol UDP -LocalPort 5005 -Action Allow -Profile Any
```

La red del hotspot figura como “Pública”; por eso `-Profile Any`.

---

## 4. Firmware de las 3 anclas

Abrí [`firmware/sniffer_c3/sniffer_c3.ino`](../firmware/sniffer_c3/sniffer_c3.ino)
y cambiá solo estas líneas:

```cpp
#define WIFI_SSID        "TFI-ASISTENCIA"   // SSID del hotspot
#define WIFI_PASS        "asistencia2026"   // clave del hotspot
#define SERVIDOR_IP      "192.168.137.1"    // IP del hotspot en la notebook
#define SERVIDOR_PUERTO  5005
#define ANCLA_ID         1                  // 1, 2 y 3
#define MODO_DESCUBRIR   2                  // todas las MAC
```

Subí el sketch a la primera placa con `ANCLA_ID 1`, después cambiá a `2` y subí
a la segunda, y a `3` en la tercera. Las tres con el mismo SSID, clave e IP;
solo cambia `ANCLA_ID`.

Si no tenés Arduino IDE en la notebook, flasheá las 3 antes de salir (paso 0) o
llevá esta PC.

---

## 5. Servidor

```powershell
cd C:\Users\danie\Desktop\Daniel\Projects\Comunicacion
python sim\presencia.py
python sim\servidor.py --real --ip 192.168.137.1 --ssid "TFI-ASISTENCIA" --clave demo
```

Salida esperada:

```
Panel docente : http://192.168.137.1:8080/?clave=demo
Página alumno : http://192.168.137.1:8080/a?t=...
QR            : http://192.168.137.1:8080/qr.png
Anclas UDP    : 0.0.0.0:5005
Modo          : REAL (UDP)
SSID (UI)     : TFI-ASISTENCIA
```

`--ip` define la IP que va en el QR y en la página del alumno. `--ssid` es solo
el texto que se muestra; poné el nombre real del hotspot para no confundir a
los alumnos.

---

## 6. Prueba

1. Abrí el panel en la notebook:
   ```
   http://192.168.137.1:8080/?clave=demo
   ```
2. Desde un teléfono conectado al hotspot, abrí:
   ```
   http://192.168.137.1:8080/salud
   ```
   Tiene que responder. Si no, es firewall o el teléfono está en datos móviles.
3. Escaneá el QR y registrate.
4. Verificá en el panel:

   - El alumno aparece en **Pendientes** con `2/3` o `3/3` anclas.
   - Pasa a **Ya registrados** en ~4 s; el contador Dentro sube.
   - Para ver `m/3`, RSSI y MAC, abrí `/api/estado` en la misma sesión del docente.

5. Probá también:
   - teléfono lejos / en el pasillo → `DUDOSO` o `FUERA`;
   - pantalla apagada → `SIN_SEÑAL` en ~8 s.

---

## 7. Límites del hotspot de Windows

- **8 clientes como máximo**: 3 anclas + 5 teléfonos. Para 30–40 alumnos hace
  falta un router/AP 2.4 GHz (ver [`01-arquitectura.md`](01-arquitectura.md)).
- **2.4 GHz obligatorio**: si el hotspot sale en 5 GHz, las anclas no conectan.
- **La notebook debe quedar despierta**: Configuración → Sistema → Energía →
  “Nunca” en suspensión, enchufada a corriente.
- **El celular se descarga**: el tethering por USB consume batería; dejalo
  enchufado si podés.
- **La IP del hotspot puede cambiar** si Windows reinicia el ICS. Si el QR deja
  de abrir, volvé a mirar `ipconfig` y reiniciá el servidor con la IP correcta.
- **Si el hotspot se apaga** al no haber clientes, reactivalo; el servidor y las
  anclas se reconectan solos.

---

## 8. Problemas frecuentes

| Síntoma | Causa | Solución |
|---|---|---|
| El ancla no conecta y ve el SSID | Hotspot en 5 GHz | Banda 2.4 GHz en la zona móvil |
| El ancla no ve el SSID | Hotspot apagado o adaptador 5 GHz-only | Prender hotspot; probar `wifi_scan`; usar AP 2.4 |
| El teléfono no abre la URL | Firewall / datos móviles | Reglas TCP 8080; apagar datos |
| El panel muestra al alumno en `SIN_SEÑAL` | Anclas con `SERVIDOR_IP` viejo | Reflashear con `192.168.137.1` |
| Todo `SIN_SEÑAL` | Página cerrada o MAC mal | Página en primer plano; registrar de nuevo |
| El QR apunta a otra IP | `--ip` incorrecto | Reiniciar con `--ip 192.168.137.1` |
| Se cae al suspender la notebook | Ahorro de energía | Suspensión “Nunca”, enchufada |

---

## 9. Checklist

- [ ] Notebook con adaptador Wi-Fi y Arduino IDE (si vas a flashear allá).
- [ ] Celular por USB con tethering activo; `ipconfig` muestra salida a Internet.
- [ ] Hotspot con SSID, clave y **banda 2.4 GHz**.
- [ ] IP del hotspot anotada (`192.168.137.1` normalmente).
- [ ] Firewall TCP 8080 y UDP 5005.
- [ ] 3 anclas flasheadas con `WIFI_SSID`, `WIFI_PASS`, `SERVIDOR_IP` del hotspot.
- [ ] `ANCLA_ID` 1/2/3 y `MODO_DESCUBRIR 2`.
- [ ] Servidor con `--real --ip <IP-hotspot> --ssid "<SSID>"`.
- [ ] `/salud` responde desde un teléfono del hotspot.
- [ ] Panel muestra `3/3` muestras y pasa a `DENTRO`.
- [ ] Notebook sin suspensión y enchufada.

---

## 10. Volver a la PC de casa

Es el camino inverso: `WIFI_SSID "Personal-288"`, `SERVIDOR_IP "192.168.1.3"`,
reflashear las 3 anclas y correr el servidor con `--ip 192.168.1.3`. Está
detallado en [`05-primera-prueba-pc.md`](05-primera-prueba-pc.md).
