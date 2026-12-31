"""Piezas para dibujar en un DXF ajeno sin tocar lo que ya tiene."""
import math
from collections.abc import Callable

from ezdxf import bbox
from ezdxf.document import Drawing
from ezdxf.enums import TextEntityAlignment as TA

from electricos.diseno.catalogo import Simbolo, catalogo
from electricos.modelo import Nivel, Punto

Transformar = Callable[[Punto], Punto]


def al_archivo(n: Nivel) -> Transformar:
    """De los metros del nivel a las unidades del archivo."""
    f, giro = n.metros_por_unidad.valor, math.radians(n.rotacion_grados)

    def t(q: Punto) -> Punto:
        x, y = q[0] / f, q[1] / f
        return (n.origen_archivo[0] + x * math.cos(giro) - y * math.sin(giro), n.origen_archivo[1] + x * math.sin(giro) + y * math.cos(giro))
    return t


def del_archivo(n: Nivel) -> Transformar:
    """Al revés: de las unidades del archivo a los metros del nivel."""
    f, giro = n.metros_por_unidad.valor, math.radians(n.rotacion_grados)

    def t(q: Punto) -> Punto:
        x, y = q[0] - n.origen_archivo[0], q[1] - n.origen_archivo[1]
        return (x * math.cos(giro) + y * math.sin(giro)) * f, (y * math.cos(giro) - x * math.sin(giro)) * f
    return t


class Lienzo:
    """Dibuja en metros. `t` y `f` llevan a las unidades del archivo; `giro` es el del nivel."""

    def __init__(self, doc: Drawing, capas: dict[str, str], estilo: str, t: Transformar, f: float, giro: float = 0):
        self.doc, self.msp, self.capas, self.estilo, self.t, self.f, self.giro = doc, doc.modelspace(), capas, estilo, t, f, giro

    def corrido(self, dx: float, dy: float) -> "Lienzo":
        """El mismo, con el origen en otro punto."""
        return Lienzo(self.doc, self.capas, self.estilo, lambda q: self.t((q[0] + dx, q[1] + dy)), self.f, self.giro)

    def linea(self, *puntos: Punto, capa: str, cerrar: bool = False, grosor: int = -1, tipo: str = "Continuous", color: int = 256) -> None:
        self.msp.add_lwpolyline([self.t(q) for q in puntos], close=cerrar, dxfattribs=self._a(capa, lineweight=grosor, linetype=tipo, color=color))

    def circulo(self, c: Punto, r: float, capa: str) -> None:
        self.msp.add_circle(self.t(c), r / self.f, dxfattribs=self._a(capa))

    def arco(self, a: Punto, b: Punto, capa: str, curva: float = 0.2, tipo: str = "Continuous") -> None:
        self.msp.add_lwpolyline([(*self.t(a), curva), (*self.t(b), 0)], format="xyb", dxfattribs=self._a(capa, linetype=tipo))

    def relleno(self, puntos: list[Punto], capa: str) -> None:
        h = self.msp.add_hatch(color=256, dxfattribs=self._a(capa))
        h.paths.add_polyline_path([self.t(q) for q in puntos], is_closed=True)

    def texto(self, s: str, q: Punto, alto: float, capa: str, al: TA = TA.MIDDLE_LEFT, color: int = 256, ancho: float = 1, giro: float = 0) -> None:
        if not s:
            return
        self.msp.add_text(s, height=alto / self.f, rotation=math.degrees(self.giro) + giro,
                          dxfattribs=self._a(capa, style=self.estilo, color=color, width=ancho)).set_placement(self.t(q), align=al)

    def simbolo(self, bloque: str, q: Punto, giro: float, capa: str, datos: dict[str, str] | None = None) -> None:
        """`datos` incluye SIMBOLO, la letra que se ve; va derecha aunque el símbolo esté girado."""
        ref = self.msp.add_blockref(bloque, self.t(q), dxfattribs=self._a(capa, rotation=giro + math.degrees(self.giro)))
        ref.set_scale(1 / self.f)
        if datos:
            ref.add_auto_attribs(datos)
            for a in ref.attribs:
                if a.dxf.tag == "SIMBOLO":
                    a.dxf.rotation, a.dxf.layer = math.degrees(self.giro), self.capas[capa]

    def _a(self, capa: str, **otros) -> dict:
        return {"layer": self.capas[capa], **otros}


def _libre(existe: Callable[[str], bool], nombre: str) -> str:
    while existe(nombre):
        nombre += "_"
    return nombre


def crear_capas(doc: Drawing) -> dict[str, str]:
    capas = {}
    for k, c in catalogo().capas.items():
        capas[k] = _libre(doc.layers.has_entry, c.nombre)
        doc.layers.add(capas[k], color=c.color)
    return capas


def crear_estilo(doc: Drawing) -> str:
    nombre = _libre(doc.styles.has_entry, "E-TEXTO")
    doc.styles.add(nombre, font="arial.ttf")
    return nombre


def rotulo_de(tipo: str) -> str:
    """La letra del símbolo en el plano."""
    t = catalogo().tipos[tipo]
    return "S" if t.clase == "apagador" else t.simbolo.texto or ""


def crear_bloques(doc: Drawing, estilo: str) -> dict[str, str]:
    """Un bloque por tipo, en metros y en la capa 0 para que tome la capa de cada inserción."""
    bloques = {}
    for tipo, t in catalogo().tipos.items():
        nombre = _libre(lambda n: n in doc.blocks, f"E_{tipo.upper().replace('-', '_')}")
        b, s = doc.blocks.new(nombre), t.simbolo
        _formas(b, s)
        # Datos que se leen al tocar el símbolo en AutoCAD; no se dibujan.
        for i, dato in enumerate(("ID", "CIRCUITO", "ALTURA", "PROTECCION")):
            b.add_attdef(dato, (0, -0.1 * i), dxfattribs={"height": 0.08, "style": estilo, "flags": 1})
        if s.texto:  # solo la S: que es de tres vías lo dice su rótulo
            b.add_attdef("SIMBOLO", text=rotulo_de(tipo), dxfattribs={"layer": "0", "height": s.texto_alto, "style": estilo}).set_placement(s.texto_en, align=TA.MIDDLE_CENTER)
        bloques[tipo] = nombre
    return bloques


def _formas(b, s: Simbolo) -> None:
    for x in s.lineas:
        b.add_lwpolyline(list(zip(x[::2], x[1::2])), dxfattribs={"layer": "0"})
    for x, y, r in s.circulos:
        b.add_circle((x, y), r, dxfattribs={"layer": "0"})
    for x in s.rellenos:
        b.add_hatch(color=256, dxfattribs={"layer": "0"}).paths.add_polyline_path(list(zip(x[::2], x[1::2])), is_closed=True)


def cajas(doc: Drawing) -> list[tuple[float, float, float, float]]:
    """Lo que ocupa cada entidad del modelo, en unidades del archivo."""
    return [(b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y) for b in bbox.multi_flat(doc.modelspace(), fast=True) if b.has_data]


def textos(doc: Drawing) -> list[tuple[float, float, float, float]]:
    """Lo que ocupa cada texto del original: nombres de cuartos, códigos de puertas y ventanas."""
    return [(b.extmin.x, b.extmin.y, b.extmax.x, b.extmax.y) for b in bbox.multi_flat(doc.modelspace().query("TEXT MTEXT"), fast=True) if b.has_data]


def espacio_libre(ocupado: list[tuple[float, float, float, float]], x: float, y0: float, y1: float, ancho: float, margen: float) -> float:
    """La primera x, desde la pedida, donde un rectángulo de ese ancho no tapa nada."""
    for a, _, b, _ in sorted(c for c in ocupado if c[3] > y0 and c[1] < y1):
        if a - margen >= x + ancho:
            break
        if b + margen > x:
            x = b + margen
    return x
