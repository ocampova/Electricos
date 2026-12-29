"""Vista del plano por capas para la web. Es una copia para mirar: nada se calcula a partir de ella."""
import gzip
import math
import sys
import time
from collections import defaultdict

from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.backend import BackendInterface
from ezdxf.addons.drawing.config import Configuration, ImagePolicy
from ezdxf.addons.drawing.properties import LayoutProperties
from ezdxf.document import Drawing
from pydantic import Field

from electricos.ingest.geometria import Caja
from electricos.modelo import Modelo

LADO = 1_000_000  # el lado mayor del dibujo, en unidades de la vista
MAX_PUNTOS = 3_000_000
LIMITE_S = 90
LADO_MINIATURA = 400
MAX_PUNTOS_MINIATURA = 1500

Puntos = list[int]  # x, y, x, y...


class Trazos(Modelo):
    color: str = Field(pattern="^#[0-9a-f]{6}$")
    lineas: list[Puntos]
    areas: list[list[Puntos]] = Field(description="Cada área es una lista de contornos; los interiores son huecos.")


class CapaDibujo(Modelo):
    nombre: str
    visible: bool
    trazos: list[Trazos]


class Dibujo(Modelo):
    ancho: int
    alto: int
    por_unidad: float = Field(description="Unidades de la vista por cada unidad del archivo.")
    completo: bool
    capas: list[CapaDibujo]
    marcas: dict[str, list[tuple[int, int, int, int]]] = Field(description="Código de hallazgo -> zonas.")

    def comprimir(self) -> bytes:
        return gzip.compress(self.model_dump_json().encode(), 6, mtime=0)


class _Excedido(Exception):
    pass


class _Receptor(BackendInterface):
    """Recibe de ezdxf cada trazo ya resuelto (bloques, textos, cotas) y lo guarda por capa y color."""

    def __init__(self, caja: Caja):
        self.x0, _, x1, self.y1 = caja
        self.escala = LADO / (max(x1 - self.x0, self.y1 - caja[1]) or 1)
        self.capas: dict[str, dict[str, Trazos]] = defaultdict(dict)
        self.puntos, self.limite = 0, time.monotonic() + LIMITE_S

    def _lista(self, vertices) -> Puntos:
        salida: Puntos = []
        for v in vertices:
            x, y = (v.x - self.x0) * self.escala, (self.y1 - v.y) * self.escala
            if not (math.isfinite(x) and math.isfinite(y)):
                return []
            p = round(x), round(y)
            if salida[-2:] != [*p]:
                salida += p
        self.puntos += len(salida) // 2
        if self.puntos > MAX_PUNTOS or time.monotonic() > self.limite:
            raise _Excedido
        return salida

    def _trazos(self, p) -> Trazos:
        color = p.color[:7].lower()
        return self.capas[p.layer].setdefault(color, Trazos(color=color, lineas=[], areas=[]))

    def _linea(self, vertices, p) -> None:
        if len(puntos := self._lista(vertices)) >= 4:
            self._trazos(p).lineas.append(puntos)

    def _area(self, contornos, p) -> None:
        if area := [c for c in map(self._lista, contornos) if len(c) >= 6]:
            self._trazos(p).areas.append(area)

    def draw_point(self, pos, properties) -> None:
        pass

    def draw_line(self, start, end, properties) -> None:
        self._linea((start, end), properties)

    def draw_solid_lines(self, lines, properties) -> None:
        for a, b in lines:
            self._linea((a, b), properties)

    def draw_path(self, path, properties) -> None:
        for parte in path.sub_paths() if path.has_sub_paths else (path,):
            self._linea(self._plano(parte), properties)

    def draw_filled_paths(self, paths, properties) -> None:
        partes = [s for p in paths for s in (p.sub_paths() if p.has_sub_paths else (p,))]
        self._area([self._plano(s) for s in partes], properties)

    def draw_filled_polygon(self, points, properties) -> None:
        self._area([points.vertices()], properties)

    def _plano(self, path):
        return path.flattening(LADO / 20_000 / self.escala) if path.has_curves else path.vertices()

    def draw_image(self, image_data, properties) -> None:
        pass

    def configure(self, config) -> None:
        pass

    def enter_entity(self, entity, properties) -> None:
        pass

    def exit_entity(self, entity) -> None:
        pass

    def set_background(self, color) -> None:
        pass

    def clear(self) -> None:
        pass

    def finalize(self) -> None:
        pass


def dibujar(doc: Drawing, caja: Caja, marcas: dict[str, list[Caja]]) -> Dibujo | None:
    """`caja` es la extensión del modelo. None si ezdxf no puede dibujar el archivo."""
    receptor = _Receptor(caja)
    ctx = RenderContext(doc)
    ctx.set_current_layout(doc.modelspace())  # carga los colores y estados de las capas
    visibles = {nombre: capa.is_visible for nombre, capa in ctx.layers.items()}
    for capa in ctx.layers.values():  # se dibujan todas; la web decide cuáles apagar
        capa.is_visible = True
    config = Configuration(max_flattening_distance=LADO / 20_000 / receptor.escala, hatching_timeout=5,
                           image_policy=ImagePolicy.IGNORE)
    completo = True
    try:
        fondo = LayoutProperties("Model", "#0f262b")  # oscuro: el color 7 sale blanco, como en AutoCAD
        Frontend(ctx, receptor, config).draw_layout(doc.modelspace(), layout_properties=fondo)
    except _Excedido:
        completo = False
    except Exception as e:  # un plano que no se puede dibujar igual tiene reporte
        print(f"sin vista previa: {type(e).__name__}: {e}", file=sys.stderr)
        return None
    x0, y0, x1, y1 = caja
    f = receptor.escala

    def zona(c: Caja) -> tuple[int, int, int, int]:
        return round((c[0] - x0) * f), round((y1 - c[3]) * f), round((c[2] - x0) * f), round((y1 - c[1]) * f)

    capas = [CapaDibujo(nombre=n, visible=visibles.get(n.lower(), True), trazos=list(t.values()))
             for n, t in sorted(receptor.capas.items())]
    return Dibujo(ancho=round((x1 - x0) * f), alto=round((y1 - y0) * f), por_unidad=f, completo=completo,
                  capas=capas, marcas={k: [zona(c) for c in v] for k, v in marcas.items() if v})


def miniatura(d: Dibujo) -> str | None:
    """Los trazos más largos como ruta SVG en un cuadro de 400 x 400. Solo letras M y L, y números."""
    # Se encuadra el dibujo principal, por si hay objetos sueltos lejos.
    x0, y0, x1, y1 = d.marcas.get("plantas", [(0, 0, d.ancho, d.alto)])[0]
    f = LADO_MINIATURA / (max(x1 - x0, y1 - y0) or 1)
    dx, dy = (LADO_MINIATURA - (x1 - x0) * f) / 2, (LADO_MINIATURA - (y1 - y0) * f) / 2
    lineas = []
    for trazos in (t for c in d.capas if c.visible for t in c.trazos):
        for p in trazos.lineas:
            xs, ys = p[::2], p[1::2]
            if x0 <= min(xs) and max(xs) <= x1 and y0 <= min(ys) and max(ys) <= y1:
                lineas.append((max(max(xs) - min(xs), max(ys) - min(ys)), xs, ys))
    lineas.sort(key=lambda t: -t[0])
    ruta, puntos = [], 0
    for _, xs, ys in lineas:
        paso = max(1, len(xs) // 12)
        indices = sorted({*range(0, len(xs), paso), len(xs) - 1})
        puntos += len(indices)
        if puntos > MAX_PUNTOS_MINIATURA:
            break
        ruta.append("M" + "L".join(f"{(xs[i] - x0) * f + dx:.0f} {(ys[i] - y0) * f + dy:.0f}" for i in indices))
    return "".join(ruta) or None
