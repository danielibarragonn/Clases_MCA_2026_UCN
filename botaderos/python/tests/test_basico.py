"""Pruebas mínimas: en terreno plano el diseño debe reproducir la planilla del caso."""
import numpy as np

from botadero3d import Grilla, Parametros, corona_cuadrada, disenar


def plano(cota=1500.0, celda=10.0, lado=3000.0):
    n = int(lado / celda) + 1
    return Grilla(0.0, 0.0, celda, np.full((n, n), cota))


def test_volumen_terreno_plano():
    g = plano()
    p = Parametros(volumen_requerido=150.0)
    r = disenar(g, corona_cuadrada(1500, 1500, 1470.75), p, cota_corona=1560.0)
    # planilla: 150,1 Mm³ con esquinas en punta; aquí las esquinas son redondeadas (algo menos)
    assert 146.0 < r.volumen < 151.0
    assert abs(r.altura_max_relleno - 60.0) < 0.5
    assert r.n_levantes == 2


def test_ajuste_de_cota():
    g = plano()
    p = Parametros(volumen_requerido=150.0)
    r = disenar(g, corona_cuadrada(1500, 1500, 1470.75), p)
    assert abs(r.volumen - 150.0) < 0.05


def test_alerta_pendiente():
    g = plano()
    X, _ = g.coords()
    g.z = 1500 - X * np.tan(np.radians(14))
    r = disenar(g, corona_cuadrada(1500, 1500, 800), Parametros(volumen_requerido=40.0))
    assert any(a.startswith("FUNDACIÓN") for a in r.alertas)
