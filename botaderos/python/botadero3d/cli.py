"""Línea de comandos: python -m botadero3d terreno.dxf [opciones]"""
from __future__ import annotations

import argparse
import os
import sys

import ezdxf
import numpy as np

from . import salidas
from .diseno import Parametros, buscar_sitio, corona_cuadrada, disenar, disenar_altura_maxima
from .terreno import grilla_desde_puntos, puntos_desde_csv, puntos_desde_dxf


def leer_corona_dxf(ruta: str, capa: str) -> np.ndarray:
    doc = ezdxf.readfile(ruta)
    for e in doc.modelspace().query("LWPOLYLINE POLYLINE"):
        if e.dxf.layer.upper() == capa.upper():
            if e.dxftype() == "LWPOLYLINE":
                return np.array([(p[0], p[1]) for p in e.get_points("xy")], float)
            return np.array([tuple(v.dxf.location)[:2] for v in e.vertices], float)
    sys.exit(f"No encontré una polilínea en la capa '{capa}' de {ruta}.")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="botadero3d", description=(
        "Diseña un botadero de estéril (corona plana, levantes y bermas) sobre topografía DXF/CSV, "
        "calcula volumen, huella y pendiente de fundación, y genera vista 3D y DXF del diseño."))
    ap.add_argument("topografia", help="DXF con curvas de nivel / 3DFACE / puntos, o CSV x,y,z")
    ap.add_argument("--capas", nargs="*", help="capas del DXF a usar como topografía (por defecto todas)")
    ap.add_argument("--celda", type=float, help="tamaño de celda de la grilla, m (por defecto ~1/300 del área)")
    g1 = ap.add_argument_group("volumen a disponer (uno de los dos)")
    g1.add_argument("--volumen", type=float, help="volumen suelto requerido, Mm³")
    g1.add_argument("--tonelaje", type=float, help="tonelaje total, Mt (usa --densidad y --esponjamiento)")
    ap.add_argument("--densidad", type=float, default=2.6, help="t/m³ in situ (2,6)")
    ap.add_argument("--esponjamiento", type=float, default=1.3, help="factor (1,3)")
    g2 = ap.add_argument_group("geometría")
    g2.add_argument("--levante", type=float, default=30, help="altura de levante, m (30)")
    g2.add_argument("--berma", type=float, default=30, help="ancho de berma, m (30)")
    g2.add_argument("--angulo", type=float, default=37, help="ángulo de reposo, ° (37)")
    g2.add_argument("--hmax", type=float, default=60, help="altura máxima geotécnica, m (60)")
    g2.add_argument("--modo", choices=["volumen", "altura", "hmax"], default="volumen", help=(
        "volumen: ajusta la cota al volumen requerido; altura: usa --altura de pie a corona; "
        "hmax: mantiene --hmax y ajusta el tamaño de la corona para recibir el volumen"))
    g2.add_argument("--altura", type=float, help="altura de pie a corona para --modo altura, m")
    g2.add_argument("--cota-corona", type=float, help="fija la cota de corona (ignora --modo)")
    g3 = ap.add_argument_group("corona (cuadrada o polígono del DXF)")
    g3.add_argument("--centro", type=float, nargs=2, metavar=("E", "N"), help="centro de la corona cuadrada")
    g3.add_argument("--lado-corona", type=float, default=1471, help="largo de la corona, m (1471)")
    g3.add_argument("--ancho-corona", type=float, help="ancho de la corona, m (igual al largo si se omite)")
    g3.add_argument("--rotacion", type=float, default=0, help="rotación de la corona, ° antihorario (0)")
    g3.add_argument("--buscar-sitio", type=int, nargs="?", const=12, metavar="N",
                    help="prueba N×N centros y usa el de menor altura y pendiente (por defecto 12)")
    g3.add_argument("--corona-dxf", help="DXF con la polilínea cerrada de la corona")
    g3.add_argument("--capa-corona", default="CORONA", help="capa de esa polilínea (CORONA)")
    g4 = ap.add_argument_group("salidas")
    g4.add_argument("--salida", default="resultado_botadero", help="carpeta de salida")
    g4.add_argument("--equidistancia", type=float, default=5, help="curvas de nivel del DXF de salida, m (5)")
    g4.add_argument("--exageracion", type=float, default=2, help="exageración vertical de la vista 3D (2)")
    g4.add_argument("--malla", action="store_true", help="agrega la superficie final como MESH al DXF")
    g4.add_argument("--color", default="#2f6db5", help="color del botadero en la vista 3D (#2f6db5)")
    g4.add_argument("--color-espesor", action="store_true", help="colorea el botadero por espesor de relleno")
    g4.add_argument("--color-levante", action="store_true", help="un color por levante (módulo) del botadero")
    g4.add_argument("--plotly-cdn", action="store_true", help="vista 3D liviana (carga plotly desde internet)")
    a = ap.parse_args(argv)

    vol = a.volumen
    if vol is None and a.tonelaje is not None:
        vol = Parametros.volumen_desde_tonelaje(a.tonelaje, a.densidad, a.esponjamiento)
    if vol is None and a.cota_corona is None:
        ap.error("indique --volumen, --tonelaje o --cota-corona")
    p = Parametros(a.levante, a.berma, a.angulo, a.hmax, vol)

    print(f"Leyendo {a.topografia} …")
    pts = puntos_desde_csv(a.topografia) if a.topografia.lower().endswith((".csv", ".txt")) \
        else puntos_desde_dxf(a.topografia, a.capas, paso=(a.celda or 10) / 2)
    g = grilla_desde_puntos(pts, a.celda)
    print(f"  {len(pts):,} puntos → grilla {g.nx}×{g.ny} de {g.celda:g} m, cotas {np.nanmin(g.z):.1f}–{np.nanmax(g.z):.1f} m")

    if a.corona_dxf:
        corona = leer_corona_dxf(a.corona_dxf, a.capa_corona)
    else:
        if a.buscar_sitio:
            if not vol:
                ap.error("--buscar-sitio necesita --volumen o --tonelaje")
            print(f"Buscando sitio en {a.buscar_sitio}×{a.buscar_sitio} centros …")
            ranking = buscar_sitio(g, a.lado_corona, p, a.buscar_sitio)
            if not ranking:
                sys.exit("Ningún centro factible: reduzca el lado de corona o el volumen.")
            for k, s in enumerate(ranking[:5], 1):
                print(f"  {k}. E {s['centro'][0]:.0f} N {s['centro'][1]:.0f}: pie–corona {s['altura_pie_corona']:.0f} m, "
                      f"pendiente media {s['pend_media']:.1f}°" + ("" if s["cumple_hmax"] else "  (excede altura máx.)"))
            cx, cy = ranking[0]["centro"]
        elif a.centro:
            cx, cy = a.centro
        else:
            X, Y = g.coords()
            m = np.isfinite(g.z)
            cx, cy = float(X[m].mean()), float(Y[m].mean())
        corona = corona_cuadrada(cx, cy, a.lado_corona, a.ancho_corona, a.rotacion)

    if a.cota_corona is not None:
        r = disenar(g, corona, p, a.cota_corona)
    elif a.modo == "altura":
        if a.altura is None:
            ap.error("--modo altura necesita --altura")
        r = disenar(g, corona, p, altura=a.altura)
    elif a.modo == "hmax":
        r, corona, cabe = disenar_altura_maxima(g, corona, p)
        lados = np.linalg.norm(np.diff(np.vstack([corona, corona[:1]]), axis=0), axis=1)
        print(f"Corona ajustada a {lados[0]:.0f} × {lados[1]:.0f} m para no superar {a.hmax:g} m"
              + ("" if cabe else f" (NO cabe: máximo {r.volumen:.1f} Mm³ en este sitio)"))
        if not cabe:
            r.alertas.insert(0, f"CAPACIDAD: con altura ≤ {a.hmax:g} m este sitio recibe como máximo {r.volumen:.1f} Mm³.")
    else:
        r = disenar(g, corona, p)
    os.makedirs(a.salida, exist_ok=True)
    res = salidas.resumen(r, p, g)
    salidas.guardar_resumen(os.path.join(a.salida, "resumen.json"), res)
    salidas.exportar_dxf(os.path.join(a.salida, "diseno_botadero.dxf"), g, r, corona, a.equidistancia, a.malla)
    salidas.exportar_csv(os.path.join(a.salida, "grilla.csv"), g, r)
    salidas.vista_3d(os.path.join(a.salida, "botadero_3d.html"), g, r, corona, p, a.exageracion,
                     "cdn" if a.plotly_cdn else True, color=a.color, por_espesor=a.color_espesor, por_levante=a.color_levante)

    print(f"\nCentro de corona    E {corona[:, 0].mean():.0f}  N {corona[:, 1].mean():.0f}")
    print(f"Cota de corona      {r.cota_corona:10.1f} m")
    print(f"Volumen             {r.volumen:10.2f} Mm³" + (f"  (requerido {vol:.2f})" if vol else ""))
    print(f"Huella              {r.huella:10.1f} ha")
    print(f"Altura pie–corona   {r.altura_pie_corona:10.1f} m  ({r.n_levantes} levantes; máx. {a.hmax:g} m)")
    print(f"Pend. fundación     {r.pend_media:10.1f} ° media, {r.pend_max:.1f}° máx.")
    for k, v in r.clases_pend.items():
        print(f"   {k:<20}{v:6.1f} % de la huella")
    for al in r.alertas:
        print("⚠ " + al)
    print(f"\nArchivos en {os.path.abspath(a.salida)}: botadero_3d.html, diseno_botadero.dxf, grilla.csv, resumen.json")


if __name__ == "__main__":
    main()
