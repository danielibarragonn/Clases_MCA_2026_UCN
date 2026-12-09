"""Genera DXF de ejemplo (curvas de nivel cada 5 m) para los sitios del caso Rajo Atacama Norte.

Coordenadas tipo UTM 19S ficticias. Uso: python ejemplos/generar_dxf_ejemplo.py
"""
import os

import contourpy
import ezdxf
import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
E0, N0, LADO, C = 380_000.0, 7_300_000.0, 4000.0, 10.0


def terreno(tipo):
    x = np.arange(0, LADO + C, C)
    X, Y = np.meshgrid(x, x)
    m = LADO / 2
    if tipo == "quebrada":  # sitio B: quebrada que baja al sur, laderas de ~6°
        eje = X - m - 0.15 * (Y - m) - 80 * np.sin(Y / 600)
        Z = 1480 + (Y - m) * np.tan(np.radians(2.5)) + np.maximum(0, np.abs(eje) - 60) * np.tan(np.radians(6))
    else:  # sitio C: pampa casi plana con ondulación suave
        Z = 1500 - (X - m) * 0.01 + 3 * np.sin(X / 500) * np.cos(Y / 700)
    return E0 + x, N0 + x, Z


def escribir(tipo, nombre, equid=5.0):
    x, y, Z = terreno(tipo)
    doc = ezdxf.new("R2010")
    doc.layers.add("CURVAS_NIVEL", color=8)
    msp = doc.modelspace()
    gen = contourpy.contour_generator(x, y, Z)
    for nv in np.arange(np.ceil(Z.min() / equid) * equid, Z.max(), equid):
        for ln in gen.lines(nv):
            if len(ln) > 1:
                msp.add_lwpolyline(ln, dxfattribs={"layer": "CURVAS_NIVEL", "elevation": float(nv)})
    ruta = os.path.join(AQUI, nombre)
    doc.saveas(ruta)
    print("Escrito", ruta)


if __name__ == "__main__":
    escribir("quebrada", "sitioB_quebrada.dxf")
    escribir("pampa", "sitioC_pampa.dxf")
