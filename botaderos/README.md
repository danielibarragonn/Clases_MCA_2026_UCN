# Diseño de botaderos de estéril

Herramientas docentes para Minería a Cielo Abierto (caso «Rajo Atacama Norte»).

| Carpeta | Qué es |
|---|---|
| `web/index.html` | App web de un solo archivo: terreno plano (igual que la planilla del caso), topografía irregular por grilla CSV, FS de talud infinito y costo de transporte. Se abre con doble clic, sin internet (salvo la tipografía). |
| `web/diseno3d.html` | **Diseñador 3D**: carga DXF de curvas de nivel o CSV en el navegador, diseña sobre el terreno real con tres modos (volumen → cota, altura fija, volumen con altura máxima → tamaño de corona), corona rectangular rotable, clic en la planta para mover, sugerencia de ubicación, curva altura–capacidad, capacidad por levante, color por levante o por espesor, **rampa de acceso** en el levante elegido (dentro del levante, en corte, o adosada al talud, en relleno; ancho, pendiente, lado y sentido configurables, con su efecto en el volumen) y exportación a DXF/CSV (incluye el eje de la rampa). Funciona sin internet (plotly va en `web/lib/`). |
| `python/` | `botadero3d`: lee topografía **DXF** (curvas de nivel, 3DFACE, puntos) o CSV, diseña el botadero con levantes y bermas, ajusta la cota de corona al volumen requerido y genera **vista 3D interactiva** y **DXF del diseño**. |

## Python: uso rápido

```bash
cd python
pip install -r requirements.txt
python ejemplos/generar_dxf_ejemplo.py          # crea sitioB_quebrada.dxf y sitioC_pampa.dxf
python -m botadero3d ejemplos/sitioB_quebrada.dxf --tonelaje 300 --celda 20
```

Resultados en `resultado_botadero/`:

- `botadero_3d.html`: vista 3D (terreno + botadero coloreado por espesor). Autocontenida; con `--plotly-cdn` pesa menos pero necesita internet.
- `diseno_botadero.dxf`: capas `TERRENO_CURVAS`, `BOTADERO_CURVAS` (superficie final), `BOTADERO_PIE`, `BOTADERO_CORONA` y, con `--malla`, `SUPERFICIE_FINAL` (MESH).
- `grilla.csv`: `x,y,z,z_final,espesor`. Las tres primeras columnas se pueden cargar en la app web.
- `resumen.json`: volumen, huella, cota de corona, alturas, levantes, pendiente de fundación por clase y alertas.

### Opciones principales

| Opción | Por defecto | |
|---|---|---|
| `--volumen` o `--tonelaje` | — | Mm³ sueltos, o Mt (con `--densidad 2.6 --esponjamiento 1.3`) |
| `--levante --berma --angulo --hmax` | 30, 30, 37, 60 | geometría del caso |
| `--centro E N --lado-corona` | centro del DXF, 1471 m | corona cuadrada |
| `--buscar-sitio [N]` | — | prueba N×N centros y elige el de menor altura pie–corona y pendiente |
| `--corona-dxf archivo.dxf --capa-corona CORONA` | — | corona de forma libre (polilínea cerrada) |
| `--modo volumen\|altura\|hmax` | volumen | ajusta la cota al volumen; usa `--altura`; o mantiene `--hmax` y ajusta el tamaño de la corona |
| `--altura` | — | altura de pie a corona para `--modo altura` |
| `--ancho-corona --rotacion` | = largo, 0° | corona rectangular rotada |
| `--color --color-espesor --color-levante` | #2f6db5 | color del botadero en la vista 3D, por espesor o por levante |
| `--cota-corona` | se ajusta | fija la cota (ignora `--modo`) |
| `--capas` | todas | capas del DXF que son topografía |
| `--celda` | ~1/300 del área | tamaño de celda de la grilla, m |

### Método

1. Las entidades del DXF se densifican (las que están enteras en cota 0, como marcos o límites, se omiten) y se interpolan a una grilla regular por triangulación lineal (TIN).
2. La superficie de diseño es una corona plana a la cota Zc; hacia afuera desciende con caras al ángulo de reposo de altura igual al levante, separadas por bermas. La distancia a la corona es euclidiana, así que las esquinas quedan redondeadas.
3. El espesor de cada celda es máx(0, diseño − terreno). El volumen es la suma de espesor × área de celda, y Zc se ajusta por bisección hasta alcanzar el volumen requerido.
4. La pendiente de fundación se calcula bajo la huella y se clasifica en <10°, 10–25°, 25–32° y >32° (BC Mine Waste Rock Pile Research Committee, 1991; Hawley y Cunning, 2017).

En terreno plano reproduce la planilla del caso: 149,8 Mm³ frente a 150,1 Mm³ del prismoide (ver `tests/`).

**Limitaciones:** es una herramienta docente. No diseña rampas, no considera asentamiento ni estabilidad (use equilibrio límite o métodos numéricos para eso) y no reemplaza un diseño de ingeniería.

Referencia: Hawley, M. y Cunning, J. (eds.) (2017). *Guidelines for Mine Waste Dump and Stockpile Design*. CSIRO Publishing.
