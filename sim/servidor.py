#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Servidor de asistencia + simulador de las 3 anclas.

Modo simulación (por defecto):
    python sim/servidor.py --ip 192.168.137.1 --clave demo

Modo real (escucha UDP de los ESP32-C3):
    python sim/servidor.py --real --ip 192.168.137.1 --clave demo

El servidor no necesita dependencias externas salvo qrcode/Pillow para el QR.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import html
import io
import json
import math
import os
import random
import re
import secrets
import socket
import statistics
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

from presencia import clasificar, detecta

try:
    import qrcode

    TIENE_QR = True
except Exception:  # pragma: no cover
    TIENE_QR = False

# ---------------------------------------------------------------------------
# Configuración del aula (ajustar con la calibración real)
# ---------------------------------------------------------------------------
ANCLAS = [(0.0, 0.0), (6.0, 0.0), (3.0, 6.0)]  # solo para el simulador

# Placeholders SOLO para generar RSSI sintético en la demo. En el modo real no
# se usan: la decisión es RSSI mediano >= umbral por ancla.
CAL = [(-41.0, 2.10), (-42.0, 2.20), (-40.5, 2.05)]

# Umbral de presencia por ancla (dBm). Calibrar en el aula: un RSSI mediano
# mayor o igual a este valor cuenta como "el ancla detecta el teléfono".
UMBRALES = [-70.0, -70.0, -70.0]
MIN_ANCLAS = 2          # anclas que deben detectar para confirmar DENTRO
ANCLAS_REQUERIDAS = 3   # si hay menos anclas con muestras -> DUDOSO

VENTANA = 9             # muestras por ancla para la mediana
TIMEOUT_MUESTRA = 8.0   # s sin muestras -> sin señal
VALIDACION_ANCLA = 3.0  # s de validez de la última muestra de un ancla

# Puntos y atenuación usados SOLO por el simulador.
PUNTOS_AULA = [
    (2.4, 1.8), (3.0, 2.2), (3.6, 1.8), (3.0, 2.8),
    (2.6, 2.4), (3.4, 2.4), (2.8, 3.4), (3.2, 3.4),
]
PUNTO_BORDE = (3.0, -0.30)   # puerta/pasillo, con un camino fuerte a A1
PUNTO_FUERA = (9.0, 3.0)     # pasillo lejano
PARED_DB = {
    "aula": (0.0, 0.0, 0.0),
    "borde": (0.0, 22.0, 22.0),   # pared bloquea A2 y A3; A1 por la puerta
    "fuera": (18.0, 18.0, 18.0),
}

NOMBRES_POR_DEFECTO = [
    "Alumno 1", "Alumno 2", "Alumno 3",
]
NOMBRES = list(NOMBRES_POR_DEFECTO)


def posicion_sim(zona: str):
    if zona == "borde":
        return PUNTO_BORDE
    if zona == "fuera":
        return PUNTO_FUERA
    return random.choice(PUNTOS_AULA)


def mac_falsa(device: str) -> str:
    """MAC estable por dispositivo para la simulación (prefijo local 02)."""
    h = hashlib.sha1(device.encode("utf-8")).hexdigest()
    return "02:" + ":".join(h[i:i + 2] for i in range(0, 10, 2))


def mac_de_ip(ip: str):
    """MAC del cliente en la LAN. Windows: arp -a; Linux: ip neigh."""
    if ip in ("127.0.0.1", "::1"):
        return None
    try:
        if os.name == "nt":
            out = subprocess.check_output(
                ["arp", "-a", ip], text=True, timeout=2, errors="ignore"
            )
        elif sys.platform == "darwin":
            out = subprocess.check_output(
                ["arp", "-n", ip], text=True, timeout=2, errors="ignore"
            )
        else:
            out = subprocess.check_output(
                ["ip", "neigh", "show", ip], text=True, timeout=2, errors="ignore"
            )
    except Exception:
        return None
    m = re.search(r"([0-9a-fA-F]{2}(?:[:-][0-9a-fA-F]{2}){5})", out)
    if not m:
        return None
    mac = m.group(1).lower().replace("-", ":")
    if mac == "00:00:00:00:00:00":
        return None
    return mac


def cargar_nombres(ruta: str | None):
    if not ruta:
        ruta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "estudiantes.txt")
    if not os.path.exists(ruta):
        return list(NOMBRES_POR_DEFECTO)
    nombres = []
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            n = linea.strip()
            if n and not n.startswith("#"):
                nombres.append(n)
    return nombres or list(NOMBRES_POR_DEFECTO)


# ---------------------------------------------------------------------------
# Estado
# ---------------------------------------------------------------------------
class Estado:
    def __init__(self, token, ip, puerto, sim, confirmar, ruido, anclas_activas):
        self.lock = threading.RLock()
        self.token = token
        self.ip = ip
        self.puerto = puerto
        self.sim = sim
        self.confirmar = max(0.0, float(confirmar))
        self.ruido = max(0.0, float(ruido))
        self.anclas_activas = set(anclas_activas)
        self.alumnos = {}
        self.por_mac = {}
        self.por_device = {}
        self.inicio = time.time()
        self.udp_ok = False
        self.ultimo_udp = 0.0
        self.n_udp = 0
        self.url = ""

    def nueva_url(self):
        self.url = f"http://{self.ip}:{self.puerto}/a?t={self.token}"

    def nueva_sesion(self):
        with self.lock:
            self.token = secrets.token_urlsafe(12)
            self.nueva_url()
            self.alumnos.clear()
            self.por_mac.clear()
            self.por_device.clear()
        return self.token, self.url

    def registrar(self, nombre, device, ip, mac):
        nombre = str(nombre or "").strip()
        device = str(device or "").strip()
        if not nombre:
            return 400, {"error": "Elegí tu nombre de la lista."}
        if len(device) < 8 or len(device) > 80:
            return 400, {"error": "Identificador de dispositivo inválido."}
        with self.lock:
            if nombre not in NOMBRES:
                return 400, {"error": "El nombre no está en la lista del curso."}
            if nombre in self.alumnos:
                a = self.alumnos[nombre]
                if a["device"] == device:
                    if mac and mac in self.por_mac and self.por_mac[mac] != nombre:
                        return 409, {"error": "Ese teléfono ya está registrado con otro nombre."}
                    if mac and a["mac"] != mac:
                        if a["mac"]:
                            self.por_mac.pop(a["mac"], None)
                        a["mac"] = mac
                        self.por_mac[mac] = nombre
                        if not a.get("confirmado"):
                            for q in a["muestras"]:
                                q.clear()
                            a["ultima"] = [0.0, 0.0, 0.0]
                            a["ultimo_ts"] = 0.0
                            a["dentro_desde"] = None
                            a["estado"] = "SIN_SEÑAL"
                            a["motivo"] = "revinculando MAC"
                            a["rssi"] = [None, None, None]
                            a["detecta"] = [False, False, False]
                            a["anclas_ok"] = 0
                            a["anclas_muestras"] = 0
                    return 200, {"ok": True, "nombre": nombre, "repetido": True,
                                 "estado": a["estado"]}
                return 409, {"error": f"{nombre} ya fue registrado desde otro dispositivo."}
            if device in self.por_device:
                return 409, {"error": f"Este dispositivo ya registró a {self.por_device[device]}."}

            origen = "lan"
            if mac is None:
                if ip in ("127.0.0.1", "::1"):
                    origen = "local"
                else:
                    origen = "remoto"
                if self.sim:
                    mac = mac_falsa(device)
                else:
                    mac = None

            if mac and mac in self.por_mac:
                return 409, {"error": "Ese teléfono ya está registrado con otro nombre."}

            a = {
                "nombre": nombre,
                "device": device,
                "mac": mac,
                "ip": ip,
                "origen": origen,
                "desde": time.time(),
                "muestras": [deque(maxlen=VENTANA) for _ in range(3)],
                "ultima": [0.0, 0.0, 0.0],
                "ultimo_ts": 0.0,
                "estado": "SIN_SEÑAL" if mac else "FUERA",
                "motivo": "esperando muestras" if mac else "sin MAC en la red del aula",
                "confirmado": False,
                "rssi": [None, None, None],
                "detecta": [False, False, False],
                "anclas_ok": 0,
                "anclas_muestras": 0,
                "dentro_desde": None,
                "zona_sim": "aula" if self.sim else None,
                "pos_real": posicion_sim("aula") if self.sim else None,
                "ultimo_latido": time.time(),
            }
            self.alumnos[nombre] = a
            self.por_device[device] = nombre
            if mac:
                self.por_mac[mac] = nombre
            return 200, {"ok": True, "nombre": nombre, "mac": mac, "origen": origen,
                         "estado": a["estado"], "motivo": a["motivo"]}

    def latir(self, device):
        with self.lock:
            nombre = self.por_device.get(device or "")
            if not nombre:
                return 404
            self.alumnos[nombre]["ultimo_latido"] = time.time()
        return 204

    def mover(self, nombre, zona):
        if zona not in ("aula", "borde", "fuera"):
            return 400, {"error": "Zona inválida."}
        with self.lock:
            a = self.alumnos.get(str(nombre or "").strip())
            if not a:
                return 404, {"error": "Alumno no registrado."}
            if not self.sim:
                return 409, {"error": "Mover solo funciona en modo simulación."}
            a["zona_sim"] = zona
            a["pos_real"] = posicion_sim(zona)
            for q in a["muestras"]:
                q.clear()
            a["ultima"] = [0.0, 0.0, 0.0]
            a["ultimo_ts"] = 0.0
            a["dentro_desde"] = None
            a["estado"] = "VERIFICANDO"
            a["motivo"] = "cambiando de zona"
            a["confirmado"] = False
            a["rssi"] = [None, None, None]
            a["detecta"] = [False, False, False]
            a["anclas_ok"] = 0
            a["anclas_muestras"] = 0
        return 200, {"ok": True}

    def procesar_muestra(self, mac, ancla, rssi):
        with self.lock:
            nombre = self.por_mac.get(mac)
            if not nombre:
                return False
            a = self.alumnos[nombre]
            ahora = time.time()
            a["muestras"][ancla].append(float(rssi))
            a["ultima"][ancla] = ahora
            a["ultimo_ts"] = ahora
            self.n_udp += 1
            self.udp_ok = True
            self.ultimo_udp = ahora
            return True

    def evaluar(self):
        with self.lock:
            ahora = time.time()
            for a in self.alumnos.values():
                if not a["mac"]:
                    a["estado"] = "FUERA"
                    a["motivo"] = "sin MAC en la red del aula"
                    continue
                if a.get("confirmado"):
                    continue
                if ahora - a["ultimo_ts"] > TIMEOUT_MUESTRA:
                    a["estado"] = "SIN_SEÑAL"
                    a["motivo"] = "sin muestras"
                    a["rssi"] = [None, None, None]
                    a["detecta"] = [False, False, False]
                    a["anclas_ok"] = 0
                    a["anclas_muestras"] = 0
                    a["dentro_desde"] = None
                    continue

                validos = [
                    i for i in range(3)
                    if i in self.anclas_activas
                    and len(a["muestras"][i]) >= 3
                    and (ahora - a["ultima"][i]) <= VALIDACION_ANCLA
                ]
                a["anclas_muestras"] = len(validos)
                a["rssi"] = [
                    round(statistics.median(a["muestras"][i]), 1) if i in validos else None
                    for i in range(3)
                ]
                a["detecta"] = [
                    detecta(a["rssi"][i], UMBRALES[i]) if a["rssi"][i] is not None else False
                    for i in range(3)
                ]
                k = sum(a["detecta"])
                a["anclas_ok"] = k
                candidato = clasificar(k, len(validos), MIN_ANCLAS)

                if candidato == "DENTRO":
                    if a["dentro_desde"] is None:
                        a["dentro_desde"] = ahora
                    transcurrido = ahora - a["dentro_desde"]
                    if transcurrido >= self.confirmar:
                        a["estado"] = "DENTRO"
                        a["motivo"] = f"asistencia confirmada ({k}/3 anclas)"
                        a["confirmado"] = True
                    else:
                        a["estado"] = "VERIFICANDO"
                        a["motivo"] = (
                            f"confirmando ({transcurrido:.0f}/{self.confirmar:.0f} s)"
                            f" · {k}/3 anclas"
                        )
                else:
                    a["dentro_desde"] = None
                    a["estado"] = candidato
                    if len(validos) < ANCLAS_REQUERIDAS:
                        a["motivo"] = f"solo {len(validos)} ancla(s) con muestras"
                    elif candidato == "FUERA":
                        a["motivo"] = "ninguna ancla detecta"
                    elif k == 1:
                        a["motivo"] = "solo 1 de 3 anclas detecta"
                    else:
                        a["motivo"] = "evidencia insuficiente"

    def _progreso(self, a, ahora):
        if a["estado"] == "DENTRO":
            return 100, 0
        if a["estado"] == "VERIFICANDO" and a.get("dentro_desde") and self.confirmar > 0:
            transcurrido = max(0.0, ahora - a["dentro_desde"])
            pct = int(transcurrido / self.confirmar * 100)
            resta = int(math.ceil(max(0.0, self.confirmar - transcurrido)))
            return min(99, pct), resta
        return 0, 0

    def estado_publico(self, device):
        with self.lock:
            nombre = self.por_device.get(device or "")
            if not nombre:
                return 404, {"error": "no registrado"}
            a = self.alumnos[nombre]
            pct, resta = self._progreso(a, time.time())
            return 200, {
                "nombre": a["nombre"],
                "estado": a["estado"],
                "motivo": a["motivo"],
                "anclas_ok": a["anclas_ok"],
                "anclas_muestras": a["anclas_muestras"],
                "progreso": pct,
                "restante": resta,
            }

    def snapshot(self, incluir_token=False):
        with self.lock:
            ahora = time.time()
            alumnos = []
            conteo = {k: 0 for k in ("DENTRO", "VERIFICANDO", "DUDOSO", "FUERA", "SIN_SEÑAL")}
            for a in sorted(self.alumnos.values(), key=lambda x: x["nombre"].lower()):
                conteo[a["estado"]] = conteo.get(a["estado"], 0) + 1
                pct, resta = self._progreso(a, ahora)
                alumnos.append({
                    "nombre": a["nombre"],
                    "estado": a["estado"],
                    "motivo": a["motivo"],
                    "mac": a["mac"],
                    "rssi": a["rssi"],
                    "detecta": a["detecta"],
                    "anclas_ok": a["anclas_ok"],
                    "anclas_muestras": a["anclas_muestras"],
                    "progreso": pct,
                    "restante": resta,
                    "zona_sim": a["zona_sim"],
                    "origen": a["origen"],
                })
            d = {
                "alumnos": alumnos,
                "lista": list(NOMBRES),
                "conteo": conteo,
                "sim": self.sim,
                "confirmar": self.confirmar,
                "umbrales": UMBRALES,
                "min_anclas": MIN_ANCLAS,
                "udp": self.udp_ok,
                "n_udp": self.n_udp,
                "ts": time.time(),
            }
            if incluir_token:
                d["token"] = self.token
                d["url"] = self.url
            return d


# ---------------------------------------------------------------------------
# Hilos
# ---------------------------------------------------------------------------
def hilo_evaluador(estado: Estado):
    while True:
        time.sleep(0.75)
        estado.evaluar()


def hilo_simulador(estado: Estado):
    while True:
        time.sleep(0.5)
        with estado.lock:
            alumnos = list(estado.alumnos.values())
        for a in alumnos:
            if not a["mac"] or a["pos_real"] is None:
                continue
            for i in estado.anclas_activas:
                ax, ay = ANCLAS[i]
                d = math.hypot(a["pos_real"][0] - ax, a["pos_real"][1] - ay)
                base = CAL[i][0] - 10.0 * CAL[i][1] * math.log10(max(d, 0.3))
                pared = PARED_DB.get(a["zona_sim"], (0.0, 0.0, 0.0))
                rssi = base + random.gauss(0.0, estado.ruido) - pared[i]
                estado.procesar_muestra(a["mac"], i, max(-95, min(-20, round(rssi))))


def hilo_udp(estado: Estado, puerto: int):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("0.0.0.0", puerto))
    except OSError as e:
        print(f"[udp] no se pudo abrir el puerto {puerto}: {e}")
        return
    print(f"[udp] escuchando en 0.0.0.0:{puerto} (formato A<id>,<mac>,<rssi>,<seq>,<ms>)")
    avisados = set()
    while True:
        try:
            data, addr = sock.recvfrom(2048)
        except OSError:
            break
        txt = data.decode("ascii", "ignore").strip()
        if not txt.startswith("A"):
            continue
        partes = txt.split(",")
        if len(partes) < 4:
            continue
        try:
            ancla = int(partes[0][1:]) - 1
            rssi = float(partes[2])
        except ValueError:
            continue
        if ancla not in (0, 1, 2) or not (-100.0 <= rssi <= 0.0):
            continue
        mac = partes[1].strip().lower().replace("-", ":")
        if not re.fullmatch(r"[0-9a-f]{2}(:[0-9a-f]{2}){5}", mac):
            continue
        if estado.procesar_muestra(mac, ancla, rssi):
            continue
        if mac not in avisados:
            avisados.add(mac)
            print(f"[udp] muestra de MAC no registrada {mac} desde {addr[0]}")


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------
LOGIN_HTML = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Panel docente</title>
<style>
:root{--bg:#f2efe7;--card:#fffefa;--ink:#151b2b;--muted:#5f6678;--line:#ded8ca;--cobalt:#1d4ed8}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--ink);
font-family:"Segoe UI",system-ui,-apple-system,sans-serif;padding:20px;
background-image:radial-gradient(#1b2b4a0b 1px,transparent 1px);background-size:22px 22px}
form{background:var(--card);border:1px solid var(--line);border-radius:22px;padding:30px;
width:min(100%,380px);box-shadow:0 18px 40px #26304a12}
.mark{width:44px;height:44px;border-radius:14px;background:var(--cobalt);color:#fff;display:grid;
place-items:center;font-size:22px;font-weight:800;margin-bottom:18px}
h1{font-size:22px;margin:0 0 6px;letter-spacing:-.02em}
p{color:var(--muted);font-size:13px;line-height:1.5;margin:0 0 18px}
input,button{width:100%;box-sizing:border-box;padding:13px 14px;border-radius:11px;font:inherit}
input{background:#f7f4ec;border:1px solid var(--line);color:var(--ink);margin-bottom:10px}
input:focus{outline:none;border-color:#a9b6e8;background:#fff;box-shadow:0 0 0 3px #1d4ed814}
button{background:var(--cobalt);border:0;color:#fff;font-weight:700;cursor:pointer;min-height:50px}
button:active{background:#1739a8}
</style></head><body>
<form method="get" action="/">
<div class="mark" aria-hidden="true">✓</div>
<h1>Panel docente</h1><p>Ingresá la clave de la sesión para ver la asistencia y el QR.</p>
<input type="password" name="clave" placeholder="Clave" autofocus aria-label="Clave">
<button>Entrar</button>
</form></body></html>"""

TEACHER_HTML = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Asistencia · Panel docente</title>
<style>
  :root{
    --bg:#f2efe7; --card:#fffefa; --card2:#f8f5ee; --ink:#151b2b; --muted:#5f6678;
    --dim:#8a8fa0; --line:#ded8ca; --line2:#eee9dd;
    --cobalt:#1d4ed8; --cobalt-soft:#e7ecfc;
    --teal:#0d7a63; --teal-soft:#dff2ea;
    --amber:#96590a; --amber-soft:#f7ead2;
    --coral:#b23b2e; --coral-soft:#f8ded8;
    --gray:#6b7280; --gray-soft:#ece9e1;
  }
  *{box-sizing:border-box}
  [hidden]{display:none!important}
  html,body{height:100%}
  body{
    margin:0;background:var(--bg);color:var(--ink);
    font:15px/1.45 "Segoe UI",system-ui,-apple-system,sans-serif;
    background-image:radial-gradient(#1b2b4a0b 1px,transparent 1px);
    background-size:22px 22px;overflow:hidden;
  }
  button,input,select{font:inherit;color:inherit}
  .mono{font-family:ui-monospace,Consolas,monospace;font-variant-numeric:tabular-nums}
  .app{height:100vh;display:flex;flex-direction:column;max-width:2200px;margin:0 auto}

  header{display:flex;justify-content:space-between;align-items:center;gap:18px;
    padding:13px 24px;border-bottom:1px solid var(--line);flex-wrap:wrap;flex:0 0 auto}
  .brand{display:flex;align-items:center;gap:12px;min-width:0}
  .mark{width:40px;height:40px;border-radius:13px;background:var(--cobalt);color:#fff;
    display:grid;place-items:center;font-size:20px;font-weight:800;flex:0 0 40px;
    box-shadow:0 6px 14px #1d4ed82e}
  .brand h1{font-size:17px;margin:0;letter-spacing:-.015em}
  .brand p{margin:2px 0 0;font-size:10.5px;color:var(--muted);letter-spacing:.09em;text-transform:uppercase}
  .brand p b{color:var(--ink);font-weight:600;text-transform:none;letter-spacing:0}
  .head-right{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
  .pill{display:inline-flex;align-items:center;gap:7px;background:#ffffffa8;border:1px solid var(--line);
    border-radius:999px;padding:6px 11px;font-size:11px;color:#4a5164;white-space:nowrap}
  .pill .dot{width:7px;height:7px;border-radius:50%;background:var(--teal);box-shadow:0 0 0 3px #0d7a6318}
  .pill.down .dot{background:var(--amber);box-shadow:0 0 0 3px #96590a1a}
  .pill.sim{color:var(--amber);border-color:#e5cf9f;background:#fbf3e1}
  .pill.sim .dot{background:var(--amber)}
  .ghost{border:1px solid var(--line);background:transparent;border-radius:9px;padding:6px 11px;
    font-size:11px;color:#5f6678;cursor:pointer;white-space:nowrap}
  .ghost:hover{border-color:#c7bfae;color:var(--ink)}
  .clock{font-family:ui-monospace,Consolas,monospace;font-size:14px;color:#3b4358;
    font-variant-numeric:tabular-nums;padding-left:4px}
  .aviso{flex:0 0 auto;padding:8px 24px;font-size:11px;line-height:1.5;
    background:#fbf3e1;color:#74551a;border-bottom:1px solid #e5cf9f}
  .aviso[hidden]{display:none}
  .aviso b{font-weight:700}

  main{flex:1;min-height:0;display:grid;
    grid-template-columns:minmax(300px,1fr) minmax(340px,1.02fr) clamp(420px,34vw,640px);
    gap:16px;padding:16px 24px}
  .col{min-width:0;min-height:0;display:flex;flex-direction:column;gap:16px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:20px;padding:18px 20px;
    box-shadow:0 1px 0 #fff inset,0 10px 24px #3a332210}

  .kicker{font-size:10px;font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:var(--cobalt)}
  .count-card{flex:1;display:flex;flex-direction:column;justify-content:center}
  .big{display:flex;align-items:baseline;gap:10px;line-height:.82;margin:10px 0 16px}
  .big b{font-size:clamp(100px,11.5vw,190px);font-weight:800;letter-spacing:-.06em;color:var(--cobalt);
    font-variant-numeric:tabular-nums;line-height:.8}
  .big span{font-size:clamp(24px,2.8vw,42px);font-weight:700;color:#a9adb9;letter-spacing:-.02em}
  .ticks{display:flex;gap:3px;margin-bottom:10px}
  .ticks i{flex:1;height:10px;min-width:2px;border-radius:2px;background:#e9e3d6}
  .ticks i.v{background:var(--cobalt)} .ticks i.d{background:var(--teal)}
  .ticks i.u{background:#d99a2b} .ticks i.f{background:var(--coral)} .ticks i.s{background:#9aa0ad}
  .paso{margin:0 0 16px;font-size:11.5px;color:var(--muted);line-height:1.5}
  .stats{display:grid;grid-template-columns:1fr 1fr;gap:8px}
  .stat{background:var(--card2);border:1px solid var(--line2);border-radius:12px;padding:8px 11px}
  .stat b{display:block;font-size:25px;line-height:1.05;font-variant-numeric:tabular-nums;font-weight:700}
  .stat span{display:block;font-size:9px;letter-spacing:.11em;text-transform:uppercase;color:var(--muted);margin-top:3px}
  .stat.v b{color:var(--cobalt)} .stat.u b{color:var(--amber)}
  .stat.f b{color:var(--coral)} .stat.s b{color:var(--gray)}

  .pauta{flex:0 0 auto;background:#f7f1e4;border-color:#e8ddc7}
  .pauta h2{font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:#7c6a48;margin:0 0 7px}
  .pauta p{margin:0;font-size:11.5px;line-height:1.6;color:#5f5a4c}
  .pauta b{color:#3f3a2d}

  .pending-card{flex:0 1 auto;display:flex;flex-direction:column;min-height:0}
  .card h2{display:flex;align-items:baseline;gap:8px;font-size:10px;letter-spacing:.15em;
    text-transform:uppercase;color:#5f6678;margin:0 0 12px;font-weight:700}
  .card h2 b{font-family:ui-monospace,Consolas,monospace;font-size:11px;color:var(--cobalt);
    letter-spacing:0;font-weight:700}
  .pending{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:8px;
    overflow:auto;min-height:0;flex:1;padding-right:2px}
  .tile{background:#fbf9f3;border:1px solid var(--line);border-left:4px solid var(--gray);
    border-radius:10px;padding:9px 12px 10px;min-width:0}
  .tile .head{display:flex;flex-direction:column;gap:1px}
  .tile b{font-size:18px;font-weight:700;letter-spacing:-.01em;line-height:1.2;white-space:normal;
    overflow-wrap:anywhere}
  .tile .st{font-size:10px;font-weight:700;letter-spacing:.07em;text-transform:uppercase;color:var(--gray);white-space:nowrap}
  .tile .meta{font-size:11px;color:var(--muted);margin-top:2px;display:flex;justify-content:space-between;gap:6px}
  .tile .track{height:4px;background:#e9e3d6;border-radius:99px;overflow:hidden;margin-top:6px}
  .tile .track i{display:block;height:100%;background:var(--cobalt);border-radius:99px;transition:width .4s}
  .tile.v{border-left-color:var(--cobalt)} .tile.v .st{color:var(--cobalt)}
  .tile.u{border-left-color:#d99a2b} .tile.u .st{color:var(--amber)}
  .tile.f{border-left-color:var(--coral)} .tile.f .st{color:var(--coral)}
  .tile.s{border-left-color:#9aa0ad} .tile.s .st{color:var(--gray)}
  .empty{padding:14px 4px;font-size:12px;line-height:1.6;color:var(--muted)}

  .wall-card{flex:1;min-height:0;display:flex;flex-direction:column}
  .wall{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:0 16px;
    overflow:auto;min-height:0;flex:1;align-content:start;padding-right:2px}
  .wall span{display:flex;align-items:center;gap:6px;font-size:15px;color:#3f4759;
    padding:6px 0;border-bottom:1px dashed #e6e0d3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .wall span::before{content:"✓";color:var(--teal);font-size:10px;font-weight:800;flex:0 0 auto}
  .wall .nada{font-size:12px;color:var(--dim);border:0;padding:6px 0}
  .wall .nada::before{content:""}

  .right{justify-content:stretch}
  .qr-card{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;
    text-align:center;padding:16px 18px 18px}
  .qr-card .kicker{margin-bottom:10px}
  .qr-copy{width:100%;display:flex;flex-direction:column;align-items:center}
  .qr-frame{display:block;width:fit-content;max-width:100%;background:#fff;border:1px solid var(--line);
    border-radius:16px;padding:10px;box-shadow:0 2px 0 #fff inset,0 10px 24px #26304a12;line-height:0;
    margin:0 auto;cursor:zoom-in}
  .qr-frame:hover{border-color:#b9c2e8;box-shadow:0 2px 0 #fff inset,0 14px 30px #1d4ed81f}
  .qr-zoom{margin:9px 0 0;border:0;background:transparent;color:var(--cobalt);font-size:11px;
    font-weight:700;cursor:pointer;text-decoration:underline;text-underline-offset:3px;padding:2px 6px}
  .qr-zoom:hover{color:#1739a8}
  #qr{display:block;width:min(100%,clamp(280px,min(36vw,56vh),620px));height:auto;aspect-ratio:1;
    image-rendering:pixelated;border-radius:6px}
  .qr-error{font-size:11px;color:var(--coral);line-height:1.5;padding:14px}
  .qr-error span{color:var(--muted)}
  .qr-error code{font-family:ui-monospace,Consolas,monospace}
  .qr-title{display:block;font-size:clamp(19px,1.8vw,26px);line-height:1.15;margin:14px 0 6px;
    letter-spacing:-.025em;text-transform:none;color:var(--ink);font-weight:750}
  h2.qr-title{font-size:clamp(19px,1.8vw,26px);letter-spacing:-.025em;text-transform:none;
    color:var(--ink);font-weight:750;margin:14px 0 6px}
  .qr-sub{margin:0 0 12px;font-size:11.5px;line-height:1.55;color:var(--muted);max-width:34ch}
  .qr-sub b{color:var(--ink)}
  .qr-open{display:inline-block;margin-top:8px;font-size:11px;font-weight:700;color:var(--cobalt);
    text-decoration:none;border-bottom:1px solid #1d4ed833;padding-bottom:1px}
  .qr-open:hover{color:#1739a8;border-color:#1739a8}
  .btn{display:inline-block;width:100%;max-width:320px;border-radius:11px;background:var(--cobalt);color:#fff;
    text-decoration:none;font-size:12px;font-weight:700;padding:10px 14px;box-shadow:0 6px 14px #1d4ed82b}
  .btn:hover{background:#1739a8}
  .url{display:block;max-width:100%;margin-top:8px;font-family:ui-monospace,Consolas,monospace;
    font-size:9.5px;color:#7c8294;text-decoration:none;word-break:break-all;line-height:1.5}
  .url:hover{color:var(--cobalt)}

  .qr-modal{position:fixed;inset:0;z-index:50;display:grid;place-items:center;padding:2vmin;
    background:#f2efe7f2;backdrop-filter:blur(3px)}
  .qr-modal[hidden]{display:none}
  .qr-modal-box{background:#fff;border:1px solid var(--line);border-radius:24px;padding:2vmin;
    display:flex;flex-direction:column;align-items:center;gap:1.4vmin;
    box-shadow:0 30px 80px #26304a33;max-width:96vw;max-height:96vh}
  #qr-big{display:block;width:min(82vmin,900px);max-width:88vw;max-height:80vh;height:auto;
    aspect-ratio:1;image-rendering:pixelated;border-radius:8px}
  .qr-modal p{margin:0;font-size:clamp(14px,2vmin,20px);color:var(--ink);font-weight:600}
  .qr-close{position:fixed;top:2vmin;right:2vmin;width:46px;height:46px;border-radius:50%;
    border:1px solid var(--line);background:#fff;color:var(--ink);font-size:26px;line-height:1;
    cursor:pointer;display:grid;place-items:center;box-shadow:0 6px 18px #26304a1a}
  .qr-close:hover{background:#f7f4ec}

  footer{flex:0 0 auto;display:flex;justify-content:space-between;align-items:center;gap:14px;
    padding:8px 24px;border-top:1px solid var(--line);background:#efebe1;flex-wrap:wrap}
  .simbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;background:#fbf3e1;
    border:1px solid #e5cf9f;border-radius:9px;padding:4px 8px;font-size:10.5px;color:#7b5a1c}
  .simbar[hidden]{display:none}
  .simbar b{font-size:9px;letter-spacing:.12em;text-transform:uppercase}
  .simbar select{background:#fffdf8;border:1px solid #ddc899;border-radius:6px;padding:3px 6px;
    font-size:10.5px;max-width:180px;color:#3f3a2d}
  .seg{display:flex;gap:3px}
  .seg button{border:1px solid #ddc899;background:#fffdf8;border-radius:6px;padding:3px 8px;
    font-size:10px;cursor:pointer;color:#6b5630}
  .seg button:hover{background:#fff;border-color:#c9ab67;color:#3f3a2d}
  .sim-msg{font-size:10px;color:#8a6a2a;min-width:0}

  @media(max-width:1180px){
    body{overflow:auto}
    .app{height:auto;min-height:100vh}
    main{grid-template-columns:minmax(0,.8fr) minmax(0,1.2fr);flex:1}
    .right{grid-column:1/-1}
    .qr-card{flex-direction:row;align-items:center;text-align:left;gap:20px;justify-content:center}
    .qr-card .kicker{position:absolute;margin:0;top:14px;left:20px}
    .qr-card{position:relative;padding-top:34px}
    .qr-frame{flex:0 0 auto}
    #qr{width:min(28vw,320px)}
    .qr-copy{display:flex;flex-direction:column;align-items:flex-start;max-width:340px}
    .qr-title{margin-top:0}
    .btn{width:auto;max-width:none}
    .wall-card{min-height:220px}
  }
  @media(max-width:760px){
    header{padding:12px 16px}
    main{grid-template-columns:1fr;padding:12px 16px;gap:12px}
    .right{order:-1}
    .qr-card{flex-direction:column;text-align:center;padding-top:16px}
    .qr-card .kicker{position:static}
    #qr{width:min(80vw,300px)}
    .qr-copy{align-items:center;max-width:100%}
    .qr-title{margin-top:12px}
    .btn{width:100%}
    .big b{font-size:110px}
    footer{padding:8px 16px}
  }
  @media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
</style>
</head>
<body>
<div class="app">
  <header>
    <div class="brand">
      <div class="mark" aria-hidden="true">✓</div>
      <div>
        <h1>Asistencia en el aula</h1>
        <p>Wi-Fi <b>__SSID__</b> · 3 anclas ESP32-C3</p>
      </div>
    </div>
    <div class="head-right">
      <span class="pill" id="conexion"><span class="dot"></span><span id="conexion-txt">Conectando…</span></span>
      <span class="pill" id="modo">—</span>
      <button class="ghost" id="reset" type="button">Nueva sesión</button>
      <span class="clock" id="reloj">--:--</span>
    </div>
  </header>

  <div id="aviso" class="aviso" hidden></div>

  <main>
    <section class="col left">
      <div class="card count-card">
        <div class="kicker">Dentro del aula</div>
        <div class="big"><b id="dentro">0</b><span>/ <span id="total">0</span></span></div>
        <div class="ticks" id="ticks" aria-hidden="true"></div>
        <p class="paso" id="paso">Esperando registros…</p>
        <div class="stats">
          <div class="stat v"><b id="ver">0</b><span>Verificando</span></div>
          <div class="stat u"><b id="dud">0</b><span>Dudoso</span></div>
          <div class="stat f"><b id="fuera">0</b><span>Fuera</span></div>
          <div class="stat s"><b id="falta">0</b><span>Sin escanear</span></div>
        </div>
      </div>
      <div class="card pauta">
        <h2>Cómo se confirma</h2>
        <p><b>2 de 3 anclas</b> detectan el teléfono durante <b><span id="seg">4</span> s</b> seguidos.
          Ahí la asistencia queda guardada, aunque el alumno cierre la página.</p>
      </div>
    </section>

    <section class="col mid">
      <div class="card pending-card">
        <h2>Pendientes <b id="pend-count">0</b></h2>
        <div id="pending" class="pending"></div>
        <div id="pending-empty" class="empty" hidden></div>
      </div>
      <div class="card wall-card">
        <h2>Ya registrados <b id="done-count">0</b></h2>
        <div id="wall" class="wall"></div>
      </div>
    </section>

    <aside class="col right">
      <div class="card qr-card">
        <div class="kicker">Entrada de alumnos</div>
        <button class="qr-frame" id="qr-frame" type="button" aria-label="Ampliar el QR"
                aria-controls="qr-modal" title="Ampliar el QR">
          <img id="qr" src="/qr.png" alt="QR para registrar la asistencia">
        </button>
        <button class="qr-zoom" id="qr-zoom" type="button" aria-controls="qr-modal">Ampliar QR</button>
        <div id="qr-error" class="qr-error" hidden>No se pudo generar el QR.<br>
          <span>Instalá <code>qrcode</code> en la notebook.</span></div>
        <div class="qr-copy">
          <h2 class="qr-title">Escaneá para entrar</h2>
          <a class="qr-open" id="abrir" target="_blank" rel="noopener">Abrir como alumno</a>
        </div>
      </div>
    </aside>
  </main>

  <footer id="pie" hidden>
    <div id="simbar" class="simbar" hidden>
      <b>Simulación</b>
      <select id="sim-nombre" aria-label="Alumno a mover"></select>
      <div class="seg">
        <button type="button" data-zona="aula">aula</button>
        <button type="button" data-zona="borde">borde</button>
        <button type="button" data-zona="fuera">fuera</button>
      </div>
      <span id="sim-msg" class="sim-msg"></span>
    </div>
  </footer>
</div>

<div class="qr-modal" id="qr-modal" hidden>
  <button class="qr-close" id="qr-close" type="button" aria-label="Cerrar QR ampliado">×</button>
  <div class="qr-modal-box">
    <img id="qr-big" src="/qr.png" alt="QR ampliado para escanear">
    <p>Escaneá para entrar · Wi-Fi __SSID__</p>
  </div>
</div>

<script>
  const $ = (s) => document.querySelector(s);
  const SLUG = {DENTRO:"d", VERIFICANDO:"v", DUDOSO:"u", FUERA:"f", "SIN_SEÑAL":"s"};
  const ORDEN = {VERIFICANDO:0, DUDOSO:1, FUERA:2, "SIN_SEÑAL":3};
  const TEXTO = {VERIFICANDO:"Verificando", DUDOSO:"Dudoso", FUERA:"Fuera", "SIN_SEÑAL":"Sin señal"};
  let qrToken = null;
  let simSig = "";
  let wallSig = null;
  let conexionOk = false;

  function el(tag, cls, texto) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (texto !== undefined) e.textContent = texto;
    return e;
  }

  function setConexion(ok) {
    conexionOk = ok;
    $("#conexion").classList.toggle("down", !ok);
    $("#conexion-txt").textContent = ok ? "En vivo" : "Reconectando…";
  }

  async function mover(nombre, zona) {
    if (!nombre) return;
    const msg = $("#sim-msg");
    msg.textContent = "Moviendo…";
    try {
      const r = await fetch("/api/mover", {method:"POST",
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify({nombre, zona})});
      const d = await r.json().catch(() => ({}));
      msg.textContent = r.ok ? "Listo" : (d.error || "No se pudo mover");
    } catch (_) {
      msg.textContent = "Sin conexión";
    }
    setTimeout(() => { msg.textContent = ""; }, 2200);
  }

  async function nuevaSesion() {
    if (!confirm("¿Nueva sesión? Se borran los registros y el QR anterior deja de valer.")) return;
    try {
      await fetch("/api/nueva-sesion", {method:"POST"});
      qrToken = null;
    } catch (_) {}
  }

  function renderTicks(lista, alumnos) {
    const caja = $("#ticks");
    const porNombre = new Map(alumnos.map((a) => [a.nombre, a]));
    caja.replaceChildren();
    for (const nombre of lista) {
      const a = porNombre.get(nombre);
      const i = document.createElement("i");
      if (a) i.className = SLUG[a.estado] || "";
      i.title = nombre + (a ? " · " + (TEXTO[a.estado] || a.estado) : " · sin escanear");
      caja.appendChild(i);
    }
  }

  function renderPendientes(alumnos, faltan) {
    const caja = $("#pending");
    const vacio = $("#pending-empty");
    const pend = alumnos.filter((a) => a.estado !== "DENTRO")
      .sort((a, b) => (ORDEN[a.estado] ?? 9) - (ORDEN[b.estado] ?? 9)
        || a.nombre.localeCompare(b.nombre, "es"));
    $("#pend-count").textContent = pend.length;
    caja.replaceChildren();
    if (!pend.length) {
      caja.hidden = true;
      vacio.hidden = false;
      vacio.textContent = faltan > 0
        ? "Los que ya escanearon están dentro. Falta que escaneen " + faltan + "."
        : "Todos los alumnos están dentro del aula.";
      return;
    }
    caja.hidden = false;
    vacio.hidden = true;
    for (const a of pend) {
      const t = el("div", "tile " + (SLUG[a.estado] || "s"));
      const head = el("div", "head");
      head.appendChild(el("b", "", a.nombre));
      head.appendChild(el("span", "st", TEXTO[a.estado] || a.estado));
      t.appendChild(head);
      const meta = el("div", "meta");
      if (a.estado === "VERIFICANDO") {
        meta.appendChild(el("span", "", "Confirmando · " + (a.anclas_ok || 0) + "/3 anclas"));
        meta.appendChild(el("span", "mono", (a.restante ?? 0) + " s"));
        t.appendChild(meta);
        const track = el("div", "track");
        const fill = document.createElement("i");
        fill.style.width = Math.max(4, Math.min(100, a.progreso || 0)) + "%";
        track.appendChild(fill);
        t.appendChild(track);
      } else {
        const razon = a.estado === "DUDOSO" ? "evidencia insuficiente"
          : a.estado === "FUERA" ? "no detectado" : "sin muestras recientes";
        meta.appendChild(el("span", "", razon));
        meta.appendChild(el("span", "mono", (a.anclas_ok || 0) + "/3 anclas"));
        t.appendChild(meta);
      }
      caja.appendChild(t);
    }
  }

  function renderMuro(dentro) {
    const caja = $("#wall");
    $("#done-count").textContent = dentro.length;
    const sig = dentro.map((a) => a.nombre).join("\u0001");
    if (sig === wallSig) return;
    wallSig = sig;
    caja.replaceChildren();
    if (!dentro.length) {
      const p = el("span", "nada", "Todavía no confirmó nadie. Los nombres aparecen acá al confirmar.");
      caja.appendChild(p);
      return;
    }
    for (const a of dentro) caja.appendChild(el("span", "", a.nombre));
  }

  function render(s) {
    const lista = (Array.isArray(s.lista) && s.lista.length)
      ? s.lista : s.alumnos.map((a) => a.nombre);
    const total = Math.max(lista.length, s.alumnos.length);
    const c = s.conteo || {};
    const registrados = new Set(s.alumnos.map((a) => a.nombre));
    const faltan = lista.filter((n) => !registrados.has(n));
    const dentro = s.alumnos.filter((a) => a.estado === "DENTRO");

    $("#dentro").textContent = c.DENTRO || 0;
    $("#total").textContent = total;
    $("#ver").textContent = c.VERIFICANDO || 0;
    $("#dud").textContent = c.DUDOSO || 0;
    $("#fuera").textContent = c.FUERA || 0;
    $("#falta").textContent = faltan.length;
    $("#seg").textContent = s.confirmar;
    $("#modo").textContent = s.sim ? "Simulación" : "Real";
    $("#modo").classList.toggle("sim", !!s.sim);

    const aviso = $("#aviso");
    if (s.sim) {
      aviso.hidden = false;
      aviso.textContent = "Modo simulación: la notebook genera las muestras de las 3 anclas, "
        + "no se está usando hardware. Para la prueba real, iniciá el servidor con --real.";
    } else if (!s.n_udp) {
      aviso.hidden = false;
      aviso.textContent = "Modo real: todavía no llegaron muestras UDP de las anclas. Revisá que "
        + "estén encendidas y que SERVIDOR_IP apunte a esta notebook (puerto 5005).";
    } else {
      aviso.hidden = true;
    }

    const pendientes = s.alumnos.length - dentro.length;
    if (!s.alumnos.length) {
      $("#paso").textContent = faltan.length
        ? "Nadie escaneó todavía · esperando el primer registro"
        : "Esperando registros…";
    } else if (!faltan.length && c.DENTRO === total) {
      $("#paso").textContent = "Todos los alumnos están dentro del aula";
    } else if (pendientes === 0) {
      $("#paso").textContent = faltan.length + " sin escanear · el resto ya está dentro";
    } else {
      $("#paso").textContent = (c.DENTRO || 0) + " de " + total + " dentro · "
        + pendientes + " pendientes"
        + (faltan.length ? " · " + faltan.length + " sin escanear" : "");
    }

    renderTicks(lista, s.alumnos);
    renderPendientes(s.alumnos, faltan.length);
    renderMuro(dentro);

    if (s.token && s.token !== qrToken) {
      qrToken = s.token;
      const src = "/qr.png?v=" + encodeURIComponent(s.token);
      $("#qr").hidden = false;
      $("#qr-error").hidden = true;
      $("#qr").src = src;
      const big = $("#qr-big");
      if (big) big.src = src;
    }
    $("#abrir").href = s.url || "#";

    const nombres = s.alumnos.map((a) => a.nombre);
    const sig = nombres.join("\u0001");
    if (sig !== simSig) {
      simSig = sig;
      const select = $("#sim-nombre");
      const previo = select.value;
      select.replaceChildren();
      if (!nombres.length) {
        const o = document.createElement("option");
        o.textContent = "Sin alumnos";
        o.value = "";
        o.disabled = true;
        select.appendChild(o);
      } else {
        for (const n of nombres) {
          const o = document.createElement("option");
          o.value = n;
          o.textContent = n;
          select.appendChild(o);
        }
        select.value = nombres.includes(previo) ? previo : nombres[0];
      }
    }
    $("#simbar").hidden = !s.sim;
    $("#pie").hidden = !s.sim;
  }

  $("#simbar").querySelectorAll("[data-zona]").forEach((b) => {
    b.addEventListener("click", () => mover($("#sim-nombre").value, b.dataset.zona));
  });
  $("#reset").addEventListener("click", nuevaSesion);
  $("#qr").addEventListener("error", () => {
    $("#qr").hidden = true;
    $("#qr-error").hidden = false;
    $("#qr-zoom").hidden = true;
  });
  $("#qr").addEventListener("load", () => {
    $("#qr").hidden = false;
    $("#qr-error").hidden = true;
    $("#qr-zoom").hidden = false;
  });

  const modalQR = $("#qr-modal");
  const abrirQR = () => { modalQR.hidden = false; };
  const cerrarQR = () => { modalQR.hidden = true; };
  $("#qr-frame").addEventListener("click", abrirQR);
  $("#qr-zoom").addEventListener("click", abrirQR);
  $("#qr-close").addEventListener("click", cerrarQR);
  modalQR.addEventListener("click", (e) => { if (e.target === modalQR) cerrarQR(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !modalQR.hidden) cerrarQR();
  });

  const es = new EventSource("/eventos");
  es.onopen = () => setConexion(true);
  es.onmessage = (e) => {
    try { render(JSON.parse(e.data)); setConexion(true); } catch (_) {}
  };
  es.onerror = () => setConexion(false);

  setInterval(() => {
    fetch("/api/estado")
      .then((r) => r.ok ? r.json() : null)
      .then((s) => { if (s) { render(s); setConexion(true); } })
      .catch(() => {});
  }, 5000);

  setInterval(() => {
    $("#reloj").textContent = new Date().toLocaleTimeString("es-AR", {hour12:false});
  }, 1000);
  $("#reloj").textContent = new Date().toLocaleTimeString("es-AR", {hour12:false});
</script>
</body>
</html>"""

STUDENT_HTML = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Asistencia · Wi-Fi del aula</title>
<style>
  :root{
    --bg:#f2efe7; --card:#fffefa; --ink:#151b2b; --muted:#5f6678; --dim:#8a8fa0;
    --line:#ded8ca; --line2:#eee9dd;
    --cobalt:#1d4ed8; --cobalt-dark:#1739a8; --cobalt-soft:#e7ecfc;
    --teal:#0d7a63; --teal-soft:#dff2ea;
    --amber:#96590a; --amber-soft:#f7ead2;
    --coral:#b23b2e; --coral-soft:#f8ded8;
    --gray:#6b7280; --gray-soft:#ece9e1;
  }
  *{box-sizing:border-box}
  [hidden]{display:none!important}
  html{-webkit-text-size-adjust:100%}
  body{
    margin:0;min-height:100dvh;background:var(--bg);color:var(--ink);
    font:15px/1.5 "Segoe UI",system-ui,-apple-system,sans-serif;
    background-image:radial-gradient(#1b2b4a0b 1px,transparent 1px);
    background-size:22px 22px;
    display:flex;justify-content:center;padding:18px 16px 26px;
  }
  button,input,select{font:inherit;color:inherit}
  .shell{width:100%;max-width:460px;display:flex;flex-direction:column;gap:14px}
  .brand{display:flex;align-items:center;gap:10px;padding:2px 4px}
  .mark{width:34px;height:34px;border-radius:11px;background:var(--cobalt);color:#fff;
    display:grid;place-items:center;font-size:17px;font-weight:800;flex:0 0 34px;
    box-shadow:0 5px 12px #1d4ed82a}
  .brand span{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
  .brand b{color:var(--ink);font-weight:600;text-transform:none;letter-spacing:0}

  .card{background:var(--card);border:1px solid var(--line);border-radius:24px;padding:22px;
    box-shadow:0 1px 0 #fff inset,0 18px 40px #26304a12;display:flex;flex-direction:column;min-width:0}
  .ctx{font-size:10px;letter-spacing:.14em;text-transform:uppercase;color:var(--dim);
    display:flex;justify-content:space-between;gap:10px;margin-bottom:12px}
  h1{font-size:30px;line-height:1.1;letter-spacing:-.03em;margin:0 0 8px;font-weight:750}
  .lead{margin:0 0 14px;font-size:13.5px;line-height:1.6;color:var(--muted)}
  .wifi{display:inline-flex;align-items:center;gap:6px;align-self:flex-start;font-size:11px;
    color:#4a5164;background:#f5f2e9;border:1px solid var(--line2);border-radius:999px;
    padding:5px 11px;margin-bottom:13px;max-width:100%}
  .wifi i{width:6px;height:6px;border-radius:50%;background:var(--teal);flex:0 0 6px}
  .wifi b{color:var(--ink);font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .sr{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;
    clip:rect(0 0 0 0);white-space:nowrap;border:0}
  .search{display:flex;align-items:center;gap:9px;border:1px solid var(--line);background:#f7f4ec;
    border-radius:12px;padding:0 12px;margin-bottom:10px;color:#8b909f}
  .search svg{flex:0 0 17px}
  .search input{flex:1;min-width:0;background:transparent;border:0;outline:none;
    padding:12px 0;font-size:13.5px;color:var(--ink)}
  .search input::placeholder{color:#9a9eab}
  .search:focus-within{border-color:#a9b6e8;background:#fff;box-shadow:0 0 0 3px #1d4ed814}
  .list{border:1px solid var(--line);border-radius:14px;overflow:auto;background:#fff;
    max-height:min(36vh,300px);-webkit-overflow-scrolling:touch}
  .row{display:flex;align-items:center;gap:10px;width:100%;background:#fff;border:0;
    border-bottom:1px solid var(--line2);padding:10px 12px;text-align:left;cursor:pointer;
    min-height:50px;font-size:14px;line-height:1.3}
  .row:last-child{border-bottom:0}
  .row:hover{background:#faf8f2}
  .row:focus-visible{outline:2px solid var(--cobalt);outline-offset:-2px}
  .ini2{width:28px;height:28px;border-radius:9px;background:#eef0f7;color:#5a6480;font-size:10px;
    font-weight:700;display:grid;place-items:center;flex:0 0 28px}
  .row .nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:#2b3143}
  .row.sel{background:var(--cobalt-soft)}
  .row.sel .ini2{background:var(--cobalt);color:#fff}
  .row.sel .nm{font-weight:600;color:#1b3a99}
  .tick{margin-left:auto;width:16px;height:16px;border-radius:50%;border:1.5px solid #ccc7b8;
    position:relative;flex:0 0 16px}
  .row.sel .tick{border-color:var(--cobalt);background:var(--cobalt)}
  .row.sel .tick::after{content:"✓";position:absolute;inset:0;color:#fff;font-size:9px;
    display:grid;place-items:center;font-weight:800}
  .nomatch{font-size:12px;color:var(--muted);margin:8px 2px 0}
  .cta{display:block;width:100%;border:0;border-radius:14px;padding:16px;font-size:15px;font-weight:700;
    background:var(--cobalt);color:#fff;cursor:pointer;margin-top:14px;min-height:54px;
    box-shadow:0 8px 18px #1d4ed82e}
  .cta:active{background:var(--cobalt-dark)}
  .cta:disabled{background:#c9c5b9;color:#fffefa;box-shadow:none;cursor:default}
  .error{color:var(--coral);font-size:12px;line-height:1.5;margin:10px 0 0;min-height:0}
  .error:empty{display:none}
  .privacy{font-size:10px;line-height:1.6;color:#969baa;text-align:center;margin:12px 0 0}

  .status{padding:26px 22px;position:relative;min-height:calc(100dvh - 96px);justify-content:center}
  .visual{display:flex;justify-content:center;margin:2px 0 18px}
  .ring{position:relative;width:172px;height:172px}
  .ring svg{transform:rotate(-90deg);display:block}
  .ring-txt{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;
    justify-content:center;gap:0}
  .ring-txt b{font-size:36px;line-height:1;letter-spacing:-.03em;font-variant-numeric:tabular-nums}
  .ring-txt span{font-size:9.5px;letter-spacing:.13em;text-transform:uppercase;color:var(--dim);margin-top:3px}
  .icon{width:96px;height:96px;border-radius:50%;display:grid;place-items:center;
    font-size:42px;font-weight:700;position:relative;line-height:1}
  .icon::after{content:"";position:absolute;inset:-8px;border-radius:50%;border:1px solid currentColor;opacity:.2}
  .icon.teal{background:var(--teal-soft);color:var(--teal)}
  .icon.amber{background:var(--amber-soft);color:var(--amber)}
  .icon.coral{background:var(--coral-soft);color:var(--coral)}
  .icon.gray{background:var(--gray-soft);color:var(--gray)}
  .signal{display:flex;align-items:flex-end;gap:3px;height:30px}
  .signal i{width:6px;border-radius:2px;background:currentColor;opacity:.35}
  .signal i:nth-child(1){height:9px}
  .signal i:nth-child(2){height:18px}
  .signal i:nth-child(3){height:28px}
  .status.dentro .signal i{opacity:1}
  .status h2{font-size:23px;line-height:1.15;letter-spacing:-.025em;margin:0 0 8px;text-align:center}
  .detalle{font-size:13px;line-height:1.6;color:var(--muted);text-align:center;
    margin:0 auto;max-width:34ch}
  .anclas{display:flex;align-items:center;justify-content:center;gap:7px;margin:16px 0 4px;
    font-size:10.5px;color:var(--muted);flex-wrap:wrap}
  .dots{display:flex;gap:3px}
  .dots i{width:7px;height:7px;border-radius:50%;background:#dcd7ca}
  .dots i.on{background:var(--teal)}
  .status.verificando .dots i.on{background:var(--cobalt)}
  .status.dudoso .dots i.on{background:var(--amber)}
  .status.fuera .dots i.on{background:var(--coral)}
  .recibo{width:100%;background:#f8f5ed;border:1px dashed #d8d1c0;border-radius:12px;
    padding:12px 14px;margin-top:18px;display:grid;gap:7px;font-size:11px}
  .recibo div{display:flex;justify-content:space-between;gap:12px;color:var(--muted)}
  .recibo b{color:#2b3143;font-weight:600;text-align:right;min-width:0}
  .nota{font-size:10.5px;line-height:1.6;color:var(--dim);text-align:center;margin:18px 0 0;
    border-top:1px solid var(--line2);padding-top:12px}
  .status .nota{margin-top:20px}
  .vacio{padding:18px 12px;font-size:12px;color:var(--muted);text-align:center}

  @media(max-width:380px){
    .card{padding:18px}
    h1{font-size:27px}
    .status h2{font-size:21px}
  }
  @media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
</style>
</head>
<body>
<main class="shell">
  <div class="brand"><span class="mark" aria-hidden="true">✓</span>
    <span>Asistencia <b>· Wi-Fi del aula</b></span></div>

  <section class="card" id="form-view">
    <div class="ctx"><span>Clase de hoy</span><span>Paso 1 de 2</span></div>
    <h1>¿Quién sos?</h1>
    <p class="lead">Elegí tu nombre de la lista. No hace falta escribir nada más.</p>
    <div class="wifi"><i></i>Wi-Fi <b id="ssid">__SSID__</b></div>

    <label class="sr" for="buscar">Buscar tu nombre</label>
    <div class="search">
      <svg width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor"
        stroke-width="1.8" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5"/>
        <path d="M12.6 12.6 17 17" stroke-linecap="round"/></svg>
      <input id="buscar" type="search" placeholder="Buscar tu nombre…" autocomplete="off"></div>

    <div class="list" id="lista" aria-label="Lista de alumnos">__NOMBRES__</div>
    <p class="nomatch" id="nomatch" hidden>No encontramos ese nombre. Revisá la lista o avisale al docente.</p>

    <button class="cta" id="btn" type="button" disabled>Confirmar asistencia</button>
    <p class="error" id="error" role="alert"></p>
    <p class="privacy">Usamos tu nombre y la señal Wi-Fi del aula solo para registrar la asistencia de esta
      clase. No accedemos a tu ubicación ni a otros datos del teléfono.</p>
  </section>

  <section class="card status" id="status" hidden aria-live="polite">
    <div class="visual" id="visual"></div>
    <h2 id="titulo"></h2>
    <p class="detalle" id="detalle"></p>
    <div class="anclas" id="anclas"></div>
    <div class="recibo" id="recibo" hidden></div>
    <p class="nota" id="nota"></p>
  </section>

  <section class="card status" id="vencida" hidden>
    <div class="visual"><div class="icon gray">!</div></div>
    <h2>La sesión cambió</h2>
    <p class="detalle">El docente inició otra sesión. Escaneá el QR nuevo de la pantalla para registrar
      tu asistencia.</p>
  </section>
</main>

<script>
  const $ = (s) => document.querySelector(s);
  const TOKEN = "__TOKEN__";
  const SSID = ($("#ssid").textContent || "").trim();
  const DEVICE = leerDevice();
  const SLUG = {DENTRO:"dentro", VERIFICANDO:"verificando", DUDOSO:"dudoso",
    FUERA:"fuera", "SIN_SEÑAL":"sin-senal"};
  const COPIAS = {
    VERIFICANDO: {
      titulo: "No cierres esta pantalla",
      detalle: "Tu teléfono ya está anotado. Estamos confirmando que estás dentro del aula.",
      nota: "Podés bajar el brillo, pero mantené la pantalla encendida hasta que termine."
    },
    DUDOSO: {
      titulo: "Todavía no alcanza",
      detalle: "Acercate al centro del aula y mantené la pantalla encendida. La verificación sigue sola.",
      nota: "La evidencia no es suficiente: hace falta que más anclas detecten tu teléfono."
    },
    FUERA: {
      titulo: "No te detectamos dentro",
      detalle: "Verificá que estés en el aula y conectado al Wi-Fi " + SSID + ". Mantené la pantalla encendida.",
      nota: "Si ya estás en el aula, avisale al docente para que revise las anclas."
    },
    "SIN_SEÑAL": {
      titulo: "Esperando señal",
      detalle: "Mantené la pantalla encendida y el Wi-Fi del aula conectado.",
      nota: "Las anclas tardan unos segundos en detectar el teléfono."
    },
    DENTRO: {
      titulo: "Asistencia confirmada",
      detalle: "Tu asistencia quedó confirmada. Ya podés cerrar esta pestaña.",
      nota: "La asistencia queda guardada aunque cierres la página."
    }
  };

  let seleccion = null;
  let registrado = false;
  let estadoActual = null;
  let latido = null;
  let poll = null;

  function el(tag, cls, texto) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (texto !== undefined) e.textContent = texto;
    return e;
  }

  function normalizar(s) {
    return (s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  }

  function uuid() {
    try {
      if (crypto.randomUUID) return crypto.randomUUID();
      const b = new Uint8Array(16);
      crypto.getRandomValues(b);
      return Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
    } catch (_) {
      return "dev-" + Math.random().toString(36).slice(2) + Date.now().toString(36);
    }
  }

  function leerDevice() {
    try {
      let d = localStorage.getItem("asistencia_device");
      if (!d) { d = uuid(); localStorage.setItem("asistencia_device", d); }
      return d;
    } catch (_) {
      return "dev-" + Math.random().toString(36).slice(2);
    }
  }

  const filas = Array.from(document.querySelectorAll("#lista .row"));
  const buscar = $("#buscar");
  if (buscar) buscar.addEventListener("input", () => {
    const q = normalizar(buscar.value.trim());
    let visibles = 0;
    for (const r of filas) {
      const ok = !q || normalizar(r.dataset.nombre).includes(q);
      r.hidden = !ok;
      if (ok) visibles++;
    }
    $("#nomatch").hidden = visibles > 0;
  });

  for (const r of filas) {
    r.addEventListener("click", () => {
      for (const otro of filas) {
        otro.classList.toggle("sel", otro === r);
        otro.setAttribute("aria-pressed", otro === r ? "true" : "false");
      }
      seleccion = r.dataset.nombre;
      $("#btn").disabled = false;
    });
  }

  async function despertar() {
    try {
      if ("wakeLock" in navigator && !document.hidden) {
        await navigator.wakeLock.request("screen");
      }
    } catch (_) {}
  }
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && estadoActual !== "DENTRO") despertar();
  });

  function empezarLatido() {
    if (latido) return;
    const latir = () => fetch("/api/latido?device=" + encodeURIComponent(DEVICE),
      {method: "POST"}).catch(() => {});
    latir();
    latido = setInterval(latir, 500);
  }

  function parar() {
    if (latido) { clearInterval(latido); latido = null; }
    if (poll) { clearInterval(poll); poll = null; }
  }

  function pintarAnclas(ok) {
    const n = Math.max(0, Math.min(3, Number(ok) || 0));
    const caja = $("#anclas");
    caja.replaceChildren();
    const dots = el("span", "dots");
    for (let i = 0; i < 3; i++) {
      const d = document.createElement("i");
      if (i < n) d.className = "on";
      dots.appendChild(d);
    }
    caja.appendChild(dots);
    caja.appendChild(el("span", "", n + " de 3 anclas detectan"));
  }

  function pintarRecibo(d) {
    const caja = $("#recibo");
    caja.replaceChildren();
    const fila = (k, v) => {
      const f = document.createElement("div");
      f.appendChild(el("span", "", k));
      f.appendChild(el("b", "", v));
      caja.appendChild(f);
    };
    fila("Estado", "Confirmada");
    fila("Wi-Fi", SSID);
    fila("Evidencia", (Math.min(3, Number(d.anclas_ok) || 3)) + " de 3 anclas");
  }

  function construirVisual(estado) {
    const caja = $("#visual");
    if (estado === "VERIFICANDO") {
      caja.innerHTML =
        '<div class="ring">' +
          '<svg width="172" height="172" viewBox="0 0 172 172" aria-hidden="true">' +
            '<circle cx="86" cy="86" r="70" fill="none" stroke="#ece7db" stroke-width="10"/>' +
            '<circle id="ring-prog" cx="86" cy="86" r="70" fill="none" stroke="#1d4ed8" ' +
              'stroke-width="10" stroke-linecap="round" stroke-dasharray="439.8" ' +
              'stroke-dashoffset="439.8"/>' +
          '</svg>' +
          '<div class="ring-txt"><b id="seg">…</b><span>restantes</span></div>' +
        '</div>';
      return;
    }
    const iconos = {
      DENTRO: ['teal', '✓'],
      DUDOSO: ['amber', '!'],
      FUERA: ['coral', '✕']
    };
    if (estado === "SIN_SEÑAL") {
      caja.innerHTML = '<div class="icon gray"><span class="signal">' +
        '<i></i><i></i><i></i></span></div>';
      return;
    }
    const [clase, glifo] = iconos[estado] || ['gray', '!'];
    caja.innerHTML = '<div class="icon ' + clase + '">' + glifo + '</div>';
  }

  function actualizarRing(d) {
    const circulo = $("#ring-prog");
    if (!circulo) return;
    const pct = Math.max(4, Math.min(100, 100 - (Number(d.progreso) || 0)));
    circulo.style.strokeDashoffset = (439.8 * (1 - pct / 100)).toFixed(1);
    const seg = $("#seg");
    const resta = Number(d.restante) || 0;
    if (seg) seg.textContent = resta > 0 ? resta : "…";
  }

  function mostrar(d) {
    registrado = true;
    $("#form-view").hidden = true;
    $("#vencida").hidden = true;
    $("#status").hidden = false;
    const estado = d.estado || "SIN_SEÑAL";
    const anterior = estadoActual;
    estadoActual = estado;
    const slug = SLUG[estado] || "sin-senal";
    $("#status").className = "card status " + slug;

    if (estado !== anterior) construirVisual(estado);
    const copia = COPIAS[estado] || COPIAS["SIN_SEÑAL"];
    $("#titulo").textContent = estado === "DENTRO" && d.nombre
      ? "Listo, " + d.nombre
      : copia.titulo;
    $("#detalle").textContent = copia.detalle;
    $("#nota").textContent = copia.nota;
    pintarAnclas(d.anclas_ok || 0);

    if (estado === "VERIFICANDO") {
      actualizarRing(d);
      $("#recibo").hidden = true;
    } else if (estado === "DENTRO") {
      pintarRecibo(d);
      $("#recibo").hidden = false;
      parar();
    } else {
      $("#recibo").hidden = true;
    }
  }

  async function consultar() {
    try {
      const r = await fetch("/api/estado?device=" + encodeURIComponent(DEVICE),
        {cache: "no-store"});
      if (r.ok) {
        const d = await r.json();
        mostrar(d);
        if (d.estado !== "DENTRO") {
          empezarLatido();
          if (!poll) poll = setInterval(consultar, 1500);
        }
      } else if (r.status === 404 && registrado) {
        parar();
        $("#status").hidden = true;
        $("#form-view").hidden = true;
        $("#vencida").hidden = false;
      }
    } catch (_) {}
  }

  async function confirmar() {
    if (!seleccion) return;
    const btn = $("#btn");
    btn.disabled = true;
    btn.textContent = "Confirmando…";
    $("#error").textContent = "";
    try {
      const r = await fetch("/api/asistencia", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({token: TOKEN, nombre: seleccion, device: DEVICE})
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(d.error || "No se pudo registrar la asistencia.");
      despertar();
      mostrar({...d, anclas_ok: d.anclas_ok || 0, progreso: 0, restante: 0});
      if ((d.estado || "") !== "DENTRO") {
        empezarLatido();
        if (poll) clearInterval(poll);
        poll = setInterval(consultar, 1500);
        setTimeout(consultar, 400);
      }
    } catch (err) {
      $("#error").textContent = err.message;
      btn.disabled = false;
      btn.textContent = "Confirmar asistencia";
    }
  }

  $("#btn").addEventListener("click", confirmar);
  consultar();
</script>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "AsistenciaAula/1.0"

    # ------------------------------------------------------------------ utils
    def log_message(self, fmt, *args):
        pass

    @property
    def estado(self) -> Estado:
        return self.server.estado

    def _html(self, code, texto):
        data = texto.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        if obj is None:
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _leer_json(self, maximo=4096):
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if n <= 0 or n > maximo:
            return None
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return None

    def _autorizado(self):
        clave = self.server.clave
        if not clave:
            return True
        cookie = self.headers.get("Cookie", "")
        for parte in cookie.split(";"):
            parte = parte.strip()
            if parte.startswith("clave="):
                return hmac.compare_digest(unquote(parte[6:]).encode("utf-8"), clave.encode("utf-8"))
        return False

    # -------------------------------------------------------------------- GET
    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)

        if u.path == "/salud":
            self._json(200, {"ok": True})
            return
        if u.path == "/favicon.ico":
            self._json(204, None)
            return

        if u.path == "/":
            if self.server.clave and "clave" in q:
                if hmac.compare_digest(unquote(q["clave"][0]).encode("utf-8"), self.server.clave.encode("utf-8")):
                    cookie = f"clave={quote(self.server.clave)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=43200"
                    self.send_response(302)
                    self.send_header("Set-Cookie", cookie)
                    self.send_header("Location", "/")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self._html(403, "<h1>Clave incorrecta</h1>")
                return
            if not self._autorizado():
                self._html(200, LOGIN_HTML)
                return
            self._html(200, TEACHER_HTML.replace("__SSID__", html.escape(self.server.ssid)))
            return

        if u.path == "/a":
            token = q.get("t", [""])[0]
            if not hmac.compare_digest(token.encode("utf-8"), self.estado.token.encode("utf-8")):
                self._html(403, "<h1>QR vencido</h1><p>Pedile al docente un QR nuevo.</p>")
                return
            filas = []
            for n in self.server.nombres:
                ini = "".join(p[0] for p in n.split()[:2]).upper()
                filas.append(
                    f'<button type="button" class="row" data-nombre="{html.escape(n, quote=True)}" '
                    f'aria-pressed="false"><span class="ini2">{html.escape(ini)}</span>'
                    f'<span class="nm">{html.escape(n)}</span>'
                    f'<span class="tick" aria-hidden="true"></span></button>'
                )
            opciones = "\n".join(filas) or (
                '<p class="vacio">No hay nombres cargados. Avisale al docente.</p>'
            )
            self._html(200, STUDENT_HTML.replace("__NOMBRES__", opciones)
                       .replace("__TOKEN__", token)
                       .replace("__SSID__", html.escape(self.server.ssid)))
            return

        if u.path == "/qr.png":
            if not self._autorizado():
                self._json(403, {"error": "no autorizado"})
                return
            if not TIENE_QR:
                self._json(503, {"error": "instalá qrcode: pip install qrcode[pil]"})
                return
            url = self.estado.url
            with self.server.qr_lock:
                if self.server.qr_cache and self.server.qr_cache[0] == url:
                    png = self.server.qr_cache[1]
                else:
                    img = qrcode.make(url, box_size=24, border=3)
                    buf = io.BytesIO()
                    img.save(buf, format="PNG")
                    png = buf.getvalue()
                    self.server.qr_cache = (url, png)
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(png)
            return

        if u.path == "/eventos":
            if not self._autorizado():
                self._json(403, {"error": "no autorizado"})
                return
            self._sse()
            return

        if u.path == "/api/estado":
            if "device" in q:
                code, obj = self.estado.estado_publico(q["device"][0])
                self._json(code, obj)
                return
            if not self._autorizado():
                self._json(403, {"error": "no autorizado"})
                return
            self._json(200, self.estado.snapshot(incluir_token=True))
            return

        self._json(404, {"error": "no encontrado"})

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            while True:
                snap = self.estado.snapshot(incluir_token=True)
                data = ("data: " + json.dumps(snap, ensure_ascii=False) + "\n\n").encode("utf-8")
                self.wfile.write(f"{len(data):X}\r\n".encode("ascii") + data + b"\r\n")
                self.wfile.flush()
                time.sleep(1.0)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    # ------------------------------------------------------------------- POST
    def do_POST(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)

        if u.path == "/api/asistencia":
            body = self._leer_json()
            if not isinstance(body, dict):
                self._json(400, {"error": "cuerpo inválido"})
                return
            if not hmac.compare_digest(str(body.get("token", "")).encode("utf-8"),
                                       self.estado.token.encode("utf-8")):
                self._json(403, {"error": "QR vencido. Pedile al docente un QR nuevo."})
                return
            ip = self.client_address[0]
            mac = mac_de_ip(ip)
            code, obj = self.estado.registrar(body.get("nombre"), body.get("device"), ip, mac)
            self._json(code, obj)
            return

        if u.path == "/api/latido":
            device = q.get("device", [""])[0]
            self._json(self.estado.latir(device), None)
            return

        if u.path == "/api/mover":
            if not self._autorizado():
                self._json(403, {"error": "no autorizado"})
                return
            body = self._leer_json()
            if not isinstance(body, dict):
                self._json(400, {"error": "cuerpo inválido"})
                return
            code, obj = self.estado.mover(body.get("nombre"), body.get("zona"))
            self._json(code, obj)
            return

        if u.path == "/api/nueva-sesion":
            if not self._autorizado():
                self._json(403, {"error": "no autorizado"})
                return
            token, url = self.estado.nueva_sesion()
            self._json(200, {"ok": True, "token": token, "url": url})
            return

        self._json(404, {"error": "no encontrado"})


# ---------------------------------------------------------------------------
# Arranque
# ---------------------------------------------------------------------------
def ips_locales():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    return sorted(ip for ip in ips if not ip.startswith(("127.", "169.254.")))


def ip_preferida():
    ips = ips_locales()
    for pref in ("192.168.", "10.", "172."):
        for ip in ips:
            if ip.startswith(pref):
                return ip
    for ip in ips:
        if not ip.startswith("100."):
            return ip
    return ips[0] if ips else "127.0.0.1"


def main():
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Asistencia por RSSI con 3 ESP32-C3 (simulador + servidor)")
    ap.add_argument("--puerto", type=int, default=8080)
    ap.add_argument("--udp", type=int, default=5005)
    ap.add_argument("--ip", default=None, help="IP de la LAN que va en el QR (ej. 192.168.137.1)")
    ap.add_argument("--clave", default=None, help="clave del panel docente (recomendada con funnel)")
    ap.add_argument("--ssid", default="Personal-288", help="SSID que se muestra en el panel y la página del alumno")
    ap.add_argument("--real", action="store_true", help="sin simulador; usa paquetes UDP de las anclas")
    ap.add_argument("--confirmar", type=float, default=4.0, help="segundos de presencia continua")
    ap.add_argument("--ruido", type=float, default=2.2, help="desvío del ruido RSSI simulado (dB)")
    ap.add_argument("--sin-ancla", type=int, action="append", default=[], help="1, 2 o 3: ancla caída")
    ap.add_argument("--nombres", default=None, help="archivo con un nombre por línea")
    args = ap.parse_args()

    global NOMBRES
    NOMBRES = cargar_nombres(args.nombres)

    anclas_activas = {0, 1, 2}
    for n in args.sin_ancla:
        if n in (1, 2, 3):
            anclas_activas.discard(n - 1)

    ip = args.ip or ip_preferida()
    token = secrets.token_urlsafe(12)
    estado = Estado(token, ip, args.puerto, not args.real, args.confirmar, args.ruido, anclas_activas)
    estado.nueva_url()

    servidor = ThreadingHTTPServer(("0.0.0.0", args.puerto), Handler)
    servidor.daemon_threads = True
    servidor.estado = estado
    servidor.clave = args.clave
    servidor.ssid = args.ssid
    servidor.nombres = NOMBRES
    servidor.qr_lock = threading.Lock()
    servidor.qr_cache = None

    print("=" * 64)
    print("  ASISTENCIA POR RSSI · 3 anclas ESP32-C3")
    print("=" * 64)
    print(f"  Panel docente : http://{ip}:{args.puerto}/" + (f"?clave={quote(args.clave)}" if args.clave else ""))
    print(f"  Página alumno : {estado.url}")
    print(f"  QR            : http://{ip}:{args.puerto}/qr.png")
    print(f"  Anclas UDP    : 0.0.0.0:{args.udp}")
    print(f"  SSID (UI)     : {args.ssid}")
    print(f"  Modo          : {'REAL (UDP)' if args.real else 'SIMULACIÓN'}")
    if args.real:
        print("  Anclas        : 3 (A1, A2, A3)")
    else:
        print(f"  Anclas        : {ANCLAS} (simulador)")
    print(f"  Umbrales      : {UMBRALES} dBm; mínimo {MIN_ANCLAS} anclas")
    print(f"  IPs locales   : {', '.join(ips_locales()) or 'ninguna'}")
    if not args.clave:
        print("  Aviso         : panel sin clave; no lo expongas con Tailscale Funnel.")
    if TIENE_QR:
        print("  QR listo      : qrcode + Pillow")
    else:
        print("  QR            : falta qrcode; pip install qrcode[pil]")
    print("  Ctrl+C para cortar.")
    print("=" * 64)

    threading.Thread(target=hilo_evaluador, args=(estado,), daemon=True).start()
    threading.Thread(target=hilo_udp, args=(estado, args.udp), daemon=True).start()
    if not args.real:
        threading.Thread(target=hilo_simulador, args=(estado,), daemon=True).start()

    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nCerrando…")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
