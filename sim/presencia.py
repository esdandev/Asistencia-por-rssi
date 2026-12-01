#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Detección de presencia por RSSI, sin trilateración.

Cada ancla decide si el teléfono está "presente" comparando su RSSI mediano
contra un umbral calibrado. El servidor cuenta cuántas anclas lo detectan.

    python sim/presencia.py
"""
from __future__ import annotations


def detecta(rssi, umbral: float) -> bool:
    """True si el RSSI mediano supera el umbral del ancla."""
    return rssi is not None and float(rssi) >= float(umbral)


def clasificar(k: int, muestras: int, minimo: int = 2) -> str:
    """Decisión de presencia a partir de las anclas que detectan.

    k        -> anclas cuyo RSSI supera su umbral (0..3)
    muestras -> anclas con muestras recientes (0..3)
    minimo   -> anclas que deben detectar para confirmar (2 por defecto)

    Si no están las 3 anclas con muestras, la decisión es DUDOSA: falta
    evidencia para descartar que el teléfono esté fuera.
    """
    k = max(0, min(3, int(k)))
    muestras = max(0, min(3, int(muestras)))
    if muestras < 3:
        return "DUDOSO"
    if k >= minimo:
        return "DENTRO"
    if k == 1:
        return "DUDOSO"
    return "FUERA"


def _autotest() -> None:
    assert detecta(-60, -65) is True
    assert detecta(-70, -65) is False
    assert detecta(None, -65) is False
    assert clasificar(3, 3) == "DENTRO"
    assert clasificar(2, 3) == "DENTRO"
    assert clasificar(1, 3) == "DUDOSO"
    assert clasificar(0, 3) == "FUERA"
    assert clasificar(2, 2) == "DUDOSO"   # falta una ancla
    assert clasificar(3, 0) == "DUDOSO"   # sin muestras
    print("presencia.py: autotest OK")


if __name__ == "__main__":
    _autotest()
