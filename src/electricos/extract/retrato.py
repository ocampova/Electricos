"""La imagen de una planta que mira el asistente: las líneas del plano y los cuartos numerados, sin ningún texto del archivo."""
import io
import math
from pathlib import Path

import shapely
from ezdxf.document import Drawing
from PIL import Image, ImageDraw, ImageFont
from shapely import Polygon

from electricos.extract.mapeo import cargar
from electricos.extract.planta import CURVAS, _curva, _recorrer, _vertices
from electricos.ingest.lectura import abrir
from electricos.modelo import Nivel, Proyecto, Recinto

LADO_PX = 1400
MARGEN_M = 0.5  # más allá están las cotas, el título y el cajetín
RELLENOS = ("#cfe8ff", "#d9f2d0", "#ffe3c2", "#eadcff", "#fff3b0", "#ffd6dc", "#cdf3ee", "#e3e3c8")
COLOR = {"puerta": "#e0480b", "ventana": "#1667d9", "vano": "#b57900"}
LINEAS = ("LINE", "LWPOLYLINE", "POLYLINE", *CURVAS)


def numerados(p: Proyecto, nivel_id: str) -> dict[int, Recinto]:
    """El número con que el asistente ve cada cuarto."""
    return dict(enumerate((r for r in p.recintos if r.nivel_id == nivel_id), 1))


def _lineas(doc: Drawing, n: Nivel):
    """Lo dibujado en la planta, en metros. Los textos, las cotas y los achurados no se leen."""
    m, f = cargar(), n.metros_por_unidad.valor
    (x0, y0), giro = n.origen_archivo, math.radians(-n.rotacion_grados)
    c, s = math.cos(giro), math.sin(giro)
    for e, capa, *_ in _recorrer(doc.modelspace(), None, None, None, 0):
        if e.dxftype() not in LINEAS or m.capa_electrica(capa):
            continue
        try:
            v = _curva(e) if e.dxftype() in CURVAS else _vertices(e)
        except (AttributeError, ValueError, ArithmeticError):
            continue
        if len(v) >= 2:
            yield [(((x - x0) * c - (y - y0) * s) * f, ((x - x0) * s + (y - y0) * c) * f) for x, y in v]


def retratar(doc: Drawing, p: Proyecto, nivel_id: str) -> bytes:
    n = next(x for x in p.niveles if x.id == nivel_id)
    cuartos = {k: Polygon(r.poligono) for k, r in numerados(p, nivel_id).items()}
    x0, y0, x1, y1 = shapely.union_all(list(cuartos.values())).buffer(MARGEN_M).bounds
    k = LADO_PX / max(x1 - x0, y1 - y0)
    px = lambda q: ((q[0] - x0) * k, (y1 - q[1]) * k)
    imagen = Image.new("RGB", (round((x1 - x0) * k), round((y1 - y0) * k)), "white")
    g = ImageDraw.Draw(imagen)
    for i, forma in cuartos.items():
        g.polygon([px(q) for q in forma.exterior.coords], fill=RELLENOS[i % len(RELLENOS)])
    for v in _lineas(doc, n):
        xs, ys = [q[0] for q in v], [q[1] for q in v]
        if max(xs) >= x0 and min(xs) <= x1 and max(ys) >= y0 and min(ys) <= y1:
            g.line([px(q) for q in v], fill="#333333", width=2)
    for a in (a for a in p.aberturas if a.nivel_id == nivel_id):
        g.line([px(q) for q in a.extremos], fill=COLOR[a.tipo], width=7)
    for i, forma in cuartos.items():
        circulo = shapely.maximum_inscribed_circle(forma, 0.05)
        (x, y), r = px(circulo.coords[0]), min(30, max(13, circulo.length * k * 0.8))
        g.ellipse([x - r, y - r, x + r, y + r], fill="white", outline="black", width=3)
        g.text((x, y), str(i), fill="black", font=ImageFont.load_default(size=r * (1.3 if i < 10 else 1.05)), anchor="mm")
    imagen.save(salida := io.BytesIO(), "PNG", optimize=True)
    return salida.getvalue()


def retratar_archivo(original: Path, p: Proyecto, nivel_id: str, salida: Path) -> None:
    with abrir(original) as lectura:
        salida.write_bytes(retratar(lectura.doc, p, nivel_id))
