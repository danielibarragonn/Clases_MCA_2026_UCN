"""Salidas: vista 3D interactiva (HTML), DXF del diseño, grilla CSV y resumen."""
from __future__ import annotations

import json

import contourpy
import ezdxf
import numpy as np
import plotly.graph_objects as go

from .diseno import Parametros, Resultado
from .terreno import Grilla


def _lineas(x, y, z, nivel):
    gen = contourpy.contour_generator(x, y, z)
    return [ln for ln in gen.lines(nivel) if len(ln) > 1]


def _niveles(z, equid):
    zmin, zmax = np.nanmin(z), np.nanmax(z)
    return np.arange(np.ceil(zmin / equid) * equid, zmax + 1e-9, equid)


def exportar_dxf(ruta: str, g: Grilla, r: Resultado, corona: np.ndarray,
                 equid: float = 5.0, malla: bool = False) -> None:
    """DXF con curvas del terreno, curvas de la superficie final, pie y corona."""
    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.M
    for nombre, color in [("TERRENO_CURVAS", 8), ("BOTADERO_CURVAS", 30), ("BOTADERO_PIE", 1),
                          ("BOTADERO_CORONA", 5), ("SUPERFICIE_FINAL", 9)]:
        doc.layers.add(nombre, color=color)
    msp = doc.modelspace()
    x = g.x0 + np.arange(g.nx) * g.celda
    y = g.y0 + np.arange(g.ny) * g.celda

    zt = np.ma.masked_invalid(g.z)
    for nv in _niveles(g.z, equid):
        for ln in _lineas(x, y, zt, nv):
            msp.add_lwpolyline(ln, dxfattribs={"layer": "TERRENO_CURVAS", "elevation": float(nv)})

    zf = np.ma.masked_where(~(r.espesor > 0), r.z_final)
    if zf.count():
        for nv in _niveles(zf.filled(np.nan), equid):
            for ln in _lineas(x, y, zf, nv):
                msp.add_lwpolyline(ln, dxfattribs={"layer": "BOTADERO_CURVAS", "elevation": float(nv)})

    esp = np.nan_to_num(r.espesor)
    for ln in _lineas(x, y, esp, 0.05):
        i = np.clip(np.round((ln[:, 0] - g.x0) / g.celda).astype(int), 0, g.nx - 1)
        j = np.clip(np.round((ln[:, 1] - g.y0) / g.celda).astype(int), 0, g.ny - 1)
        msp.add_polyline3d(np.column_stack([ln, np.nan_to_num(g.z[j, i])]), dxfattribs={"layer": "BOTADERO_PIE"})

    msp.add_lwpolyline(corona[:, :2], close=True,
                       dxfattribs={"layer": "BOTADERO_CORONA", "elevation": r.cota_corona})

    if malla:
        paso = max(1, int(np.ceil(max(g.nx, g.ny) / 250)))
        zs = r.z_final[::paso, ::paso]
        xs, ys = x[::paso], y[::paso]
        m = msp.add_mesh(dxfattribs={"layer": "SUPERFICIE_FINAL"})
        with m.edit_data() as md:
            idx = -np.ones(zs.shape, int)
            for jj in range(zs.shape[0]):
                for ii in range(zs.shape[1]):
                    if np.isfinite(zs[jj, ii]):
                        idx[jj, ii] = len(md.vertices)
                        md.vertices.append((xs[ii], ys[jj], zs[jj, ii]))
            for jj in range(zs.shape[0] - 1):
                for ii in range(zs.shape[1] - 1):
                    q = [idx[jj, ii], idx[jj, ii + 1], idx[jj + 1, ii + 1], idx[jj + 1, ii]]
                    if min(q) >= 0:
                        md.faces.append(q)
    doc.saveas(ruta)


def vista_3d(ruta: str, g: Grilla, r: Resultado, corona: np.ndarray, p: Parametros,
             exageracion: float = 2.0, plotly_js: str | bool = True, titulo: str = "Botadero de estéril",
             color: str = "#2f6db5", por_espesor: bool = False, por_levante: bool = False) -> None:
    """HTML interactivo con el terreno y el botadero. plotly_js=True lo deja autocontenido (sirve sin internet)."""
    paso = max(1, int(np.ceil(max(g.nx, g.ny) / 220)))
    X, Y = g.coords()
    X, Y = X[::paso, ::paso], Y[::paso, ::paso]
    zt = g.z[::paso, ::paso]
    esp = r.espesor[::paso, ::paso]
    zb = np.where(esp > 0.5, r.z_final[::paso, ::paso], np.nan)
    tierra = [[0, "#e9cfa3"], [0.5, "#c99a62"], [1, "#8a5a33"]]
    roca = [[0, "#dfe8f4"], [1, color]] if por_espesor else [[0, color], [1, color]]
    sc, cmin, cmax, cbar = np.where(esp > 0.5, esp, np.nan), 0, max(r.altura_max_relleno, 1), dict(title="Espesor (m)", len=0.6, x=1.0)
    if por_levante:  # un color por levante (módulo), contado desde la corona
        nl = max(1, r.n_levantes)
        lev = np.clip(np.floor((r.cota_corona - zb + 1e-6) / p.altura_levante), 0, nl - 1)
        pal = [color, "#e07b39", "#3c9d5d", "#b8429c", "#d4b106", "#4fb3bf", "#8c564b", "#6b6b6b"]
        roca = [c for q in range(nl) for c in ([q / nl, pal[q % len(pal)]], [(q + 1) / nl, pal[q % len(pal)]])]
        sc, cmin, cmax = lev, -0.5, nl - 0.5
        cbar = dict(title="Levante", tickvals=list(range(nl)), ticktext=[str(q + 1) for q in range(nl)], len=0.6, x=1.0)
    fig = go.Figure()
    fig.add_surface(x=X, y=Y, z=zt, colorscale=tierra, showscale=False, name="Terreno",
                    hovertemplate="E %{x:.0f}<br>N %{y:.0f}<br>Cota %{z:.1f} m<extra>Terreno</extra>",
                    lighting=dict(ambient=0.55, diffuse=0.8, roughness=0.9), opacity=1)
    fig.add_surface(x=X, y=Y, z=zb + 0.3, surfacecolor=sc, colorscale=roca,
                    cmin=cmin, cmax=cmax, name="Botadero",
                    showscale=por_espesor or por_levante, colorbar=cbar,
                    customdata=esp, hovertemplate="E %{x:.0f}<br>N %{y:.0f}<br>Cota %{z:.1f} m"
                                                  "<br>Espesor %{customdata:.1f} m<extra>Botadero</extra>",
                    lighting=dict(ambient=0.5, diffuse=0.9, specular=0.1, roughness=0.8))
    cc = np.vstack([corona[:, :2], corona[:1, :2]])
    fig.add_scatter3d(x=cc[:, 0], y=cc[:, 1], z=np.full(len(cc), r.cota_corona + 1), mode="lines",
                      line=dict(color="#c0392b", width=5), name="Corona", hoverinfo="skip")
    rx, ry = np.ptp(X), np.ptp(Y)
    rz = np.nanmax(r.z_final) - np.nanmin(g.z)
    s = max(rx, ry)
    res = (f"Volumen {r.volumen:.1f} Mm³ · huella {r.huella:.1f} ha · corona {r.cota_corona:.0f} m · "
           f"altura pie–corona {r.altura_pie_corona:.0f} m ({r.n_levantes} levantes) · "
           f"pendiente fundación media {r.pend_media:.1f}°")
    fig.update_layout(
        title=dict(text=f"<b>{titulo}</b><br><span style='font-size:14px'>{res}</span>", x=0.01),
        scene=dict(xaxis_title="Este (m)", yaxis_title="Norte (m)", zaxis_title="Cota (m)",
                   aspectmode="manual", aspectratio=dict(x=rx / s, y=ry / s, z=max(rz * exageracion / s, 0.05)),
                   camera=dict(eye=dict(x=-1.4, y=-1.5, z=0.9))),
        margin=dict(l=0, r=0, t=80, b=0), font=dict(family="Arial", size=14),
        legend=dict(x=0.01, y=0.9), paper_bgcolor="white")
    fig.write_html(ruta, include_plotlyjs=plotly_js, full_html=True,
                   config={"displaylogo": False, "locale": "es"})


def exportar_csv(ruta: str, g: Grilla, r: Resultado) -> None:
    """Grilla x,y,z_terreno,z_final,espesor (las tres primeras columnas sirven para la app web)."""
    X, Y = g.coords()
    m = np.isfinite(g.z)
    datos = np.column_stack([X[m], Y[m], g.z[m], r.z_final[m], r.espesor[m]])
    np.savetxt(ruta, datos, delimiter=",", fmt="%.2f", header="x,y,z,z_final,espesor", comments="")


def resumen(r: Resultado, p: Parametros, g: Grilla) -> dict:
    return {
        "grilla": {"nx": g.nx, "ny": g.ny, "celda_m": g.celda},
        "parametros": p.__dict__,
        "cota_corona_m": round(r.cota_corona, 2),
        "volumen_Mm3": round(r.volumen, 3),
        "huella_ha": round(r.huella, 2),
        "altura_max_relleno_m": round(r.altura_max_relleno, 1),
        "altura_pie_corona_m": round(r.altura_pie_corona, 1),
        "n_levantes": r.n_levantes,
        "pendiente_fundacion_media_grados": round(r.pend_media, 2),
        "pendiente_fundacion_max_grados": round(r.pend_max, 2),
        "clases_pendiente_pct_huella": {k: round(v, 1) for k, v in r.clases_pend.items()},
        "alertas": r.alertas,
    }


def guardar_resumen(ruta: str, datos: dict) -> None:
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
