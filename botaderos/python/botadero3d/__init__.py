"""botadero3d: diseño docente de botaderos de estéril sobre topografía DXF."""
from .diseno import Parametros, Resultado, corona_cuadrada, disenar
from .terreno import Grilla, grilla_desde_puntos, puntos_desde_csv, puntos_desde_dxf

__all__ = ["Parametros", "Resultado", "corona_cuadrada", "disenar", "Grilla",
           "grilla_desde_puntos", "puntos_desde_csv", "puntos_desde_dxf"]
__version__ = "0.1.0"
