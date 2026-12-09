"""Lectura de topografía desde DXF y construcción de la grilla de cotas (DEM)."""
from __future__ import annotations

from dataclasses import dataclass

import ezdxf
import numpy as np
from scipy.interpolate import griddata


@dataclass
class Grilla:
    """Grilla regular de cotas. z[j, i] corresponde a (x0 + i*celda, y0 + j*celda)."""
    x0: float
    y0: float
    celda: float
    z: np.ndarray  # (ny, nx), NaN fuera de los datos

    @property
    def nx(self) -> int:
        return self.z.shape[1]

    @property
    def ny(self) -> int:
        return self.z.shape[0]

    def coords(self):
        x = self.x0 + np.arange(self.nx) * self.celda
        y = self.y0 + np.arange(self.ny) * self.celda
        return np.meshgrid(x, y)

    def pendiente(self) -> np.ndarray:
        """Pendiente del terreno en grados (diferencias centrales)."""
        gy, gx = np.gradient(self.z, self.celda)
        return np.degrees(np.arctan(np.hypot(gx, gy)))


def _densificar(pts: np.ndarray, paso: float) -> np.ndarray:
    """Agrega puntos intermedios a una polilínea para que ningún tramo supere 'paso'."""
    if len(pts) < 2:
        return pts
    out = [pts[:1]]
    for a, b in zip(pts[:-1], pts[1:]):
        n = max(1, int(np.ceil(np.linalg.norm(b[:2] - a[:2]) / paso)))
        t = np.linspace(0, 1, n + 1)[1:, None]
        out.append(a + (b - a) * t)
    return np.vstack(out)


def puntos_desde_dxf(ruta: str, capas: list[str] | None = None, paso: float = 5.0) -> np.ndarray:
    """Extrae puntos (x, y, z) de un DXF de topografía.

    Lee curvas de nivel (LWPOLYLINE con elevación, POLYLINE 2D/3D, SPLINE), LINE,
    3DFACE y POINT. Si 'capas' se indica, solo usa esas capas (sin distinguir mayúsculas).
    """
    doc = ezdxf.readfile(ruta)
    filtro = {c.upper() for c in capas} if capas else None
    bloques: list[np.ndarray] = []
    for e in doc.modelspace():
        if filtro and e.dxf.layer.upper() not in filtro:
            continue
        t = e.dxftype()
        try:
            if t == "LWPOLYLINE":
                z = e.dxf.elevation
                xy = np.array([(p[0], p[1]) for p in e.get_points("xy")], float)
                if e.closed and len(xy) > 1:
                    xy = np.vstack([xy, xy[:1]])
                p = np.column_stack([xy, np.full(len(xy), z)])
                bloques.append(_densificar(p, paso))
            elif t == "POLYLINE":
                if e.is_poly_face_mesh or e.is_polygon_mesh:
                    p = np.array([tuple(v.dxf.location) for v in e.vertices], float)
                    bloques.append(p)
                else:
                    p = np.array([tuple(v.dxf.location) for v in e.vertices], float)
                    if e.is_2d_polyline:
                        p[:, 2] = e.dxf.elevation.z
                    if e.is_closed and len(p) > 1:
                        p = np.vstack([p, p[:1]])
                    bloques.append(_densificar(p, paso))
            elif t == "SPLINE":
                p = np.array([tuple(v) for v in e.flattening(paso / 4)], float)
                bloques.append(_densificar(p, paso))
            elif t == "LINE":
                p = np.array([tuple(e.dxf.start), tuple(e.dxf.end)], float)
                bloques.append(_densificar(p, paso))
            elif t == "3DFACE":
                bloques.append(np.array([tuple(e.dxf.get(f"vtx{k}")) for k in range(4)], float))
            elif t == "POINT":
                bloques.append(np.array([tuple(e.dxf.location)], float))
        except Exception:  # entidad corrupta: se omite
            continue
    if not bloques:
        raise ValueError("El DXF no tiene curvas, líneas, 3DFACE ni puntos utilizables"
                         + (f" en las capas {sorted(filtro)}" if filtro else "") + ".")
    # Entidades completas en cota 0 (límites de área, marcos) junto a curvas con cota: se descartan
    if any(np.ptp(b[:, 2]) > 0 or b[0, 2] != 0 for b in bloques):
        cero = [b for b in bloques if not np.any(b[:, 2])]
        if cero and len(cero) < len(bloques):
            print(f"  Aviso: se omitieron {len(cero)} entidades con cota 0 (probables límites o marcos).")
            bloques = [b for b in bloques if np.any(b[:, 2])]
    pts = np.vstack(bloques)
    pts = pts[np.isfinite(pts).all(axis=1)]
    if np.ptp(pts[:, 2]) == 0:
        raise ValueError("Todas las entidades tienen la misma cota (¿curvas sin elevación?). "
                         "Revise que las polilíneas tengan su cota asignada.")
    return pts


def puntos_desde_csv(ruta: str) -> np.ndarray:
    """Lee puntos x,y,z desde CSV (coma, punto y coma o tabulación; encabezado opcional)."""
    filas = []
    with open(ruta, encoding="utf-8-sig") as f:
        for linea in f:
            linea = linea.strip()
            if not linea or linea.startswith("#"):
                continue
            sep = ";" if ";" in linea else "\t" if "\t" in linea else ","
            partes = [v.strip().replace(",", ".") if sep != "," else v.strip() for v in linea.split(sep)]
            try:
                filas.append([float(v) for v in partes[:3]])
            except ValueError:
                continue  # encabezado
    return np.array(filas, float)


def grilla_desde_puntos(pts: np.ndarray, celda: float | None = None, margen: float = 0.0) -> Grilla:
    """Interpola una grilla regular por triangulación lineal (TIN) de los puntos."""
    xmin, ymin = pts[:, :2].min(axis=0) - margen
    xmax, ymax = pts[:, :2].max(axis=0) + margen
    if celda is None:
        celda = float(np.ceil(max(xmax - xmin, ymax - ymin) / 300))
    nx = int((xmax - xmin) // celda) + 1
    ny = int((ymax - ymin) // celda) + 1
    if nx * ny > 4_000_000:
        raise ValueError(f"Grilla de {nx}×{ny} celdas: aumente el tamaño de celda.")
    # quitar duplicados en planta (curvas cerradas, vértices repetidos)
    _, idx = np.unique(np.round(pts[:, :2], 3), axis=0, return_index=True)
    pts = pts[np.sort(idx)]
    x = xmin + np.arange(nx) * celda
    y = ymin + np.arange(ny) * celda
    X, Y = np.meshgrid(x, y)
    z = griddata(pts[:, :2], pts[:, 2], (X, Y), method="linear")
    return Grilla(float(xmin), float(ymin), float(celda), z)
