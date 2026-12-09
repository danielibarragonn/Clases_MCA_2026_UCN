"""Diseño del botadero sobre una grilla de terreno: corona plana, levantes y bermas."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import distance_transform_edt

from .terreno import Grilla


@dataclass
class Parametros:
    altura_levante: float = 30.0      # m
    ancho_berma: float = 30.0         # m
    angulo_reposo: float = 37.0       # °
    altura_maxima: float = 60.0       # m, límite geotécnico
    volumen_requerido: float | None = None  # Mm³ (suelto)

    @staticmethod
    def volumen_desde_tonelaje(tonelaje_mt: float, densidad: float, esponjamiento: float) -> float:
        """Volumen suelto (Mm³) = tonelaje / densidad in situ × esponjamiento."""
        return tonelaje_mt / densidad * esponjamiento


@dataclass
class Resultado:
    cota_corona: float
    volumen: float            # Mm³
    huella: float             # ha
    espesor: np.ndarray       # m, (ny, nx)
    z_final: np.ndarray       # superficie final = máx(terreno, diseño)
    altura_max_relleno: float
    altura_pie_corona: float
    n_levantes: int
    pend_media: float
    pend_max: float
    clases_pend: dict = field(default_factory=dict)  # % de la huella por clase
    toca_borde: bool = False
    alertas: list[str] = field(default_factory=list)


def mascara_poligono(g: Grilla, poligono: np.ndarray) -> np.ndarray:
    """Celdas cuyo centro cae dentro del polígono (x, y)."""
    X, Y = g.coords()
    px, py = poligono[:, 0], poligono[:, 1]
    dentro = np.zeros(X.shape, bool)
    j = len(px) - 1
    for i in range(len(px)):  # regla par-impar (ray casting), vectorizada sobre la grilla
        cruza = ((py[i] > Y) != (py[j] > Y)) & (
            X < (px[j] - px[i]) * (Y - py[i]) / ((py[j] - py[i]) or 1e-12) + px[i])
        dentro ^= cruza
        j = i
    return dentro


def corona_cuadrada(cx: float, cy: float, lado: float, ancho: float | None = None, rotacion: float = 0.0) -> np.ndarray:
    """Corona rectangular (lado × ancho, cuadrada si ancho es None) rotada 'rotacion' grados antihorario."""
    a, b = lado / 2, (ancho if ancho else lado) / 2
    c, s = np.cos(np.radians(rotacion)), np.sin(np.radians(rotacion))
    loc = np.array([[-a, -b], [a, -b], [a, b], [-a, b]])
    return np.column_stack([cx + loc[:, 0] * c - loc[:, 1] * s, cy + loc[:, 0] * s + loc[:, 1] * c])


def escalar(corona: np.ndarray, f: float) -> np.ndarray:
    c = corona[:, :2].mean(axis=0)
    return c + (corona[:, :2] - c) * f


def distancia_a_corona(g: Grilla, corona: np.ndarray) -> np.ndarray:
    """Distancia horizontal (m) de cada celda al borde de la corona; 0 dentro."""
    dentro = mascara_poligono(g, corona)
    if not dentro.any():
        raise ValueError("La corona no contiene ninguna celda de la grilla: revise su ubicación o tamaño.")
    d = distance_transform_edt(~dentro, sampling=g.celda)
    return np.where(dentro, 0.0, np.maximum(d - g.celda / 2, 0.0))


def perfil_escalonado(d: np.ndarray, p: Parametros) -> np.ndarray:
    """Descenso (m) bajo la corona a distancia d: cara de levante a ángulo de reposo, luego berma."""
    ta = np.tan(np.radians(p.angulo_reposo))
    a = p.altura_levante / ta
    per = a + p.ancho_berma
    k = np.floor(d / per)
    r = d - k * per
    return k * p.altura_levante + np.where(r < a, r * ta, p.altura_levante)


def evaluar(g: Grilla, d: np.ndarray, caida: np.ndarray, zc: float, celda2: float) -> float:
    e = zc - caida - g.z
    return float(np.nansum(np.where(e > 0, e, 0)) * celda2 / 1e6)


def _altura(g: Grilla, caida: np.ndarray, zc: float) -> float:
    m = (zc - caida - g.z) > 0
    return float(zc - np.nanmin(g.z[m])) if m.any() else 0.0


def _cota_para_altura(g: Grilla, caida: np.ndarray, H: float) -> float:
    lo, hi = np.nanmin(g.z), np.nanmax(g.z) + 3000
    for _ in range(60):
        m = (lo + hi) / 2
        if _altura(g, caida, m) < H:
            lo = m
        else:
            hi = m
    return (lo + hi) / 2


def disenar_altura_maxima(g: Grilla, corona: np.ndarray, p: Parametros, pasos: int = 24):
    """Corona más pequeña (escalando la dada) que recibe el volumen sin superar p.altura_maxima.

    Devuelve (resultado, corona_ajustada, cabe). Si ningún tamaño alcanza, usa el de mayor capacidad.
    """
    if not p.volumen_requerido:
        raise ValueError("El modo altura máxima necesita el volumen requerido.")
    X, Y = g.coords()
    m = np.isfinite(g.z)
    c = corona[:, :2].mean(axis=0)
    ext = np.abs(corona[:, :2] - c).max(axis=0)
    fmax = max(0.05, min((c[0] - X[m].min()) / ext[0], (X[m].max() - c[0]) / ext[0],
                         (c[1] - Y[m].min()) / ext[1], (Y[m].max() - c[1]) / ext[1]))

    def vol(f):
        try:
            caida = perfil_escalonado(distancia_a_corona(g, escalar(corona, f)), p)
        except ValueError:
            return 0.0
        zc = _cota_para_altura(g, caida, p.altura_maxima)
        e = zc - caida - g.z
        return float(np.nansum(np.where(e > 0, e, 0)) * g.celda ** 2 / 1e6)

    prev, vmejor, barrido = 0.03, -1.0, []
    for q in range(1, pasos + 1):
        f = 0.03 + (fmax - 0.03) * q / pasos
        v = vol(f)
        barrido.append((f, v))
        vmejor = max(vmejor, v)
        if v >= p.volumen_requerido:
            lo, hi = prev, f
            for _ in range(18):
                md = (lo + hi) / 2
                lo, hi = (md, hi) if vol(md) < p.volumen_requerido else (lo, md)
            cor = escalar(corona, hi)
            return disenar(g, cor, p, altura=p.altura_maxima), cor, True
        prev = f
    mejor = next(f for f, v in barrido if v >= 0.98 * vmejor)  # la corona más chica con ~ la capacidad máxima
    cor = escalar(corona, mejor)
    return disenar(g, cor, p, altura=p.altura_maxima), cor, False


def disenar(g: Grilla, corona: np.ndarray, p: Parametros, cota_corona: float | None = None,
            altura: float | None = None) -> Resultado:
    """Diseña el botadero.

    - cota_corona dada: se usa tal cual.
    - altura dada: cota tal que la altura de pie a corona sea esa.
    - ninguna: cota ajustada para recibir p.volumen_requerido.
    """
    d = distancia_a_corona(g, corona)
    caida = perfil_escalonado(d, p)
    c2 = g.celda ** 2
    if cota_corona is None and altura is not None:
        cota_corona = _cota_para_altura(g, caida, altura)
    if cota_corona is None:
        if not p.volumen_requerido:
            raise ValueError("Indique la cota de corona o el volumen requerido.")
        lo, hi = np.nanmin(g.z), np.nanmax(g.z) + 3000
        for _ in range(60):
            m = (lo + hi) / 2
            if evaluar(g, d, caida, m, c2) < p.volumen_requerido:
                lo = m
            else:
                hi = m
        cota_corona = (lo + hi) / 2

    zd = cota_corona - caida
    e = np.where(np.isfinite(g.z), zd - g.z, np.nan)
    esp = np.where(e > 0, e, 0.0)
    pie = esp > 0
    n = int(pie.sum())
    pend = g.pendiente()
    pf = pend[pie & np.isfinite(pend)]
    clases = {}
    if pf.size:
        lims = [("plana <10°", 0, 10), ("moderada 10–25°", 10, 25), ("pronunciada 25–32°", 25, 32), ("extrema >32°", 32, 91)]
        clases = {k: float(((pf >= a) & (pf < b)).mean() * 100) for k, a, b in lims}
    borde = bool(pie[0, :].any() or pie[-1, :].any() or pie[:, 0].any() or pie[:, -1].any())
    h_tot = float(cota_corona - np.nanmin(g.z[pie])) if n else 0.0
    r = Resultado(
        cota_corona=float(cota_corona),
        volumen=float(esp.sum() * c2 / 1e6),
        huella=n * c2 / 1e4,
        espesor=esp,
        z_final=np.where(pie, zd, g.z),
        altura_max_relleno=float(esp.max()) if n else 0.0,
        altura_pie_corona=h_tot,
        n_levantes=int(np.ceil(h_tot / p.altura_levante - 1e-9)) if n else 0,
        pend_media=float(pf.mean()) if pf.size else 0.0,
        pend_max=float(pf.max()) if pf.size else 0.0,
        clases_pend=clases,
        toca_borde=borde,
    )
    r.alertas = _alertas(r, p)
    return r


def _alertas(r: Resultado, p: Parametros) -> list[str]:
    a = []
    if r.huella == 0:
        return ["La corona queda bajo el terreno: suba la cota o mueva la corona."]
    if r.altura_pie_corona > p.altura_maxima + 0.5:
        a.append(f"ALTURA: {r.altura_pie_corona:.0f} m de pie a corona ({r.n_levantes} levantes) supera "
                 f"el máximo geotécnico de {p.altura_maxima:.0f} m.")
    if r.pend_media >= 10 or r.pend_max >= 15:
        a.append(f"FUNDACIÓN: pendiente media {r.pend_media:.1f}°, máxima {r.pend_max:.1f}°. Sobre 10–15° "
                 "la fundación favorece el deslizamiento por la base; requiere caracterización, drenaje "
                 "basal y análisis de estabilidad (Hawley y Cunning, 2017).")
    if r.toca_borde:
        a.append("BORDE: el botadero llega al borde de la topografía; el volumen real necesita más terreno.")
    if p.volumen_requerido and abs(r.volumen - p.volumen_requerido) / p.volumen_requerido > 0.02:
        a.append(f"VOLUMEN: capacidad {r.volumen:.1f} Mm³ frente a {p.volumen_requerido:.1f} Mm³ requeridos.")
    return a


def buscar_sitio(g: Grilla, lado_corona: float, p: Parametros, n: int = 12) -> list[dict]:
    """Prueba una malla de n×n centros posibles y ordena los sitios factibles.

    Criterio docente: primero los que respetan la altura máxima, luego menor altura de pie a
    corona y menor pendiente de fundación. Descarta coronas fuera de los datos o que tocan el borde.
    """
    X, Y = g.coords()
    m = np.isfinite(g.z)
    xs = np.linspace(X[m].min() + lado_corona, X[m].max() - lado_corona, n)
    ys = np.linspace(Y[m].min() + lado_corona, Y[m].max() - lado_corona, n)
    out = []
    for cy in ys:
        for cx in xs:
            cor = corona_cuadrada(cx, cy, lado_corona)
            if not np.isfinite(g.z[mascara_poligono(g, cor)]).all():
                continue
            try:
                r = disenar(g, cor, p)
            except ValueError:
                continue
            if r.toca_borde or not np.isfinite(r.altura_pie_corona):
                continue
            out.append({"centro": (float(cx), float(cy)), "altura_pie_corona": r.altura_pie_corona,
                        "pend_media": r.pend_media, "huella": r.huella, "cota_corona": r.cota_corona,
                        "cumple_hmax": r.altura_pie_corona <= p.altura_maxima + 0.5})
    out.sort(key=lambda d: (not d["cumple_hmax"], d["altura_pie_corona"] + 3 * d["pend_media"]))
    return out
