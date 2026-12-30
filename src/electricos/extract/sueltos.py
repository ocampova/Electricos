"""Planos donde todo viene agrupado o explotado: abre las láminas y vuelve a juntar los símbolos dibujados con líneas.

Una oficina puede entregar cada lámina como un solo bloque, con la casa adentro y los símbolos en líneas sueltas. Aquí se
deja el plano como los demás: la casa a la vista y cada símbolo en su bloque. Lo que es cada uno lo sigue diciendo la simbología.
"""
import hashlib
import math
import re
from dataclasses import dataclass, field

import numpy as np
from ezdxf import bbox
from ezdxf.document import Drawing
from ezdxf.entities import Insert

from electricos.extract.mapeo import Mapeo

LAMINA_M = 3.0  # un bloque más grande no es un símbolo ni un mueble
PROFUNDIDAD = 4
MAX_PIEZAS = 120_000
RADIO_M = (0.03, 0.4)
PARECIDO = 0.12  # en radios del círculo: el mismo símbolo dibujado a otro tamaño
JUNTO_M = 0.6
LETRAS = re.compile(r"[A-ZÑ]{1,3}\d?")
TRES_VIAS = re.compile(r"3\s*[A-ZÑ]{1,2}(\s*,\s*[A-ZÑ]{1,2})*")
TABLERO = re.compile(r"(T[A-Z0-9]{1,2})\s*/\s*\d")

INTEMPERIE = "TOMA SUELTA INTEMPERIE WP"


def _capa(e, contenedora: str | None) -> str:
    propia = e.dxf.get("layer", "0")
    return contenedora if contenedora is not None and propia == "0" else propia


def abrir_laminas(doc: Drawing, metros: float, m: Mapeo) -> None:
    """Cambia cada lámina metida en un bloque por lo que lleva adentro. Solo si trae algo eléctrico."""
    msp, cache = doc.modelspace(), bbox.Cache()
    piezas = 0

    def electrico(e: Insert) -> bool:
        return m.capa_electrica(e.dxf.layer) or any(m.capa_electrica(x.dxf.get("layer", "0")) for x in doc.blocks.get(e.dxf.name) or ())

    def grande(e) -> bool:
        if not isinstance(e, Insert) or m.bloque(e.dxf.name) or e.mcount > 1 or e.dxf.name not in doc.blocks:
            return False
        c = bbox.extents([e], fast=True, cache=cache)
        return c.has_data and max(c.size.x, c.size.y) * metros > LAMINA_M

    def abrir(e: Insert, nivel: int) -> list:
        nonlocal piezas
        capa, salida = e.dxf.layer, []
        dentro = [*e.virtual_entities(), *(a.copy() for a in e.attribs)]
        piezas += len(dentro)
        for x in dentro:
            x.dxf.layer = _capa(x, capa)
            if nivel < PROFUNDIDAD and piezas < MAX_PIEZAS and grande(x):
                salida += abrir(x, nivel + 1)
            else:
                salida.append(x)
        return salida

    for e in list(msp.query("INSERT")):
        try:
            if not grande(e) or not electrico(e) or piezas + len(doc.blocks[e.dxf.name]) > MAX_PIEZAS:
                continue
            nuevas = abrir(e, 1)
        except Exception:  # un bloque dañado se queda como estaba
            continue
        for x in nuevas:
            if x.dxftype() == "ATTRIB":  # suelto no es válido en el modelo; se guarda como texto
                x = _texto(doc, x)
            msp.add_entity(x)
        msp.delete_entity(e)


def _texto(doc: Drawing, a):
    from ezdxf.entities import Text
    t = Text.new(dxfattribs={"text": a.dxf.text, "insert": a.dxf.insert, "height": a.dxf.get("height", 1), "layer": a.dxf.layer}, doc=doc)
    return t


@dataclass
class _Circulo:
    x: float
    y: float
    r: float
    adentro: list[float] = field(default_factory=list)  # radios de los círculos concéntricos, en radios de este
    lineas: list[tuple[float, float, float, float]] = field(default_factory=list)  # en radios, desde el centro
    letras: str = ""

    def rasgos(self) -> list[tuple[float, float, float]]:
        """Cada línea sin su giro: a qué distancia empieza, a cuál termina y cuánto mide."""
        return sorted((*sorted((math.hypot(a, b), math.hypot(c, d))), math.dist((a, b), (c, d))) for a, b, c, d in self.lineas)

    def igual(self, o: "_Circulo") -> bool:
        a, b = self.rasgos(), o.rasgos()
        if self.letras != o.letras or len(a) != len(b) or len(self.adentro) != len(o.adentro):
            return False
        if any(abs(p - q) > PARECIDO for p, q in zip(sorted(self.adentro), sorted(o.adentro))):
            return False
        for x in a:
            if (i := next((i for i, y in enumerate(b) if all(abs(p - q) <= PARECIDO for p, q in zip(x, y))), None)) is None:
                return False
            b.pop(i)
        return True

    def es_toma(self) -> bool:
        """Un círculo con dos rayas iguales y paralelas que salen hacia la pared."""
        if len(self.lineas) != 2 or self.adentro:
            return False
        (a, b, c, d), (e, f, g, h) = self.lineas
        u, v = (c - a, d - b), (g - e, h - f)
        return abs(math.hypot(*u) - math.hypot(*v)) <= PARECIDO and abs(u[0] * v[1] - u[1] * v[0]) < 0.1 * math.hypot(*u) * math.hypot(*v)


def _circulos(circulos: list, rayas: np.ndarray, textos: list) -> list[_Circulo]:
    salida: list[_Circulo] = []
    for x, y, r in sorted(circulos, key=lambda c: -c[2]):
        if dentro := next((c for c in salida if math.dist((c.x, c.y), (x, y)) < 0.1 * c.r), None):
            if (k := r / dentro.r) < 0.95 and all(abs(k - o) > 0.05 for o in dentro.adentro):  # hay quien lo dibuja dos veces
                dentro.adentro.append(k)
            continue
        salida.append(_Circulo(x, y, r))
    for c in salida:
        if len(rayas):
            q = (rayas - np.array([c.x, c.y, c.x, c.y])) / c.r
            a, d = q[:, :2], q[:, 2:] - q[:, :2]
            largo = np.hypot(*d.T)
            t = np.clip(-np.einsum("ij,ij->i", a, d) / np.maximum(largo, 1e-9) ** 2, 0, 1)
            # Las que tocan el círculo. Las largas son guías y tuberías que pasan por ahí.
            for linea in q[(np.hypot(*(a + d * t[:, None]).T) <= 1.05) & (largo > 0.3) & (largo <= 4)]:
                puntas = sorted([tuple(linea[:2]), tuple(linea[2:])])
                if all(math.dist(puntas[0], o[:2]) + math.dist(puntas[1], o[2:]) > 0.1 for o in c.lineas):
                    c.lineas.append((*puntas[0], *puntas[1]))
        c.letras = next((t for t, x, y in textos if LETRAS.fullmatch(t) and math.dist((x, y), (c.x, c.y)) <= 0.95 * c.r), "")
    return salida


def _bloque(doc: Drawing, nombre: str, lineas: list, circulos: list, letras: str = "") -> str:
    if nombre not in doc.blocks:
        b = doc.blocks.new(nombre)
        for a, b_, c, d in lineas:
            b.add_line((a, b_), (c, d))
        for r in circulos:
            b.add_circle((0, 0), r)
        if letras:
            b.add_text(letras, height=1).set_placement((-0.5, -0.5))
    return nombre


def _huella(c: _Circulo) -> str:
    return hashlib.sha256(repr([c.letras, [round(r, 1) for r in sorted(c.adentro)], [[round(v * 4) for v in x] for x in c.rasgos()]]).encode()).hexdigest()[:12]


def juntar_simbolos(doc: Drawing, metros: float, m: Mapeo) -> None:
    """Agrega un bloque por cada símbolo dibujado con piezas sueltas en una capa eléctrica."""
    msp, cache = doc.modelspace(), bbox.Cache()
    circulos, rayas, textos, cajas = [], [], [], []
    for e in msp:
        try:
            if not m.capa_electrica(e.dxf.get("layer", "0")):
                continue
            match e.dxftype():
                case "CIRCLE" if RADIO_M[0] * 0.2 <= e.dxf.radius * metros <= RADIO_M[1]:
                    circulos.append((e.dxf.center.x, e.dxf.center.y, e.dxf.radius))
                case "LINE":
                    rayas.append((e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y))
                case "LWPOLYLINE" if not e.has_arc and len(e) <= 8:
                    v = [(p[0], p[1]) for p in e.get_points("xy")]
                    rayas += [(*a, *b) for a, b in zip(v, v[1:] + (v[:1] if e.closed else []))]
                    if len(v) == 4 and e.closed:
                        cajas.append((sum(p[0] for p in v) / 4, sum(p[1] for p in v) / 4))
                case "TEXT" | "MTEXT":
                    c = bbox.extents([e], fast=True, cache=cache)
                    if c.has_data and (t := e.plain_text().strip().upper()):
                        textos.append((t, c.center.x, c.center.y))
        except Exception:  # una entidad dañada no impide ver el resto
            continue
    junto = JUNTO_M / metros

    def poner(nombre: str, x: float, y: float, escala: float) -> None:
        msp.add_blockref(nombre, (x, y), dxfattribs={"layer": "E-SUELTOS", "xscale": escala, "yscale": escala, "zscale": escala})

    vistos = [c for c in _circulos(circulos, np.array(rayas).reshape(-1, 4), textos)
              if c.r * metros >= RADIO_M[0] and (c.lineas or c.adentro or c.letras)]
    intemperie = set()
    for t, x, y in textos:
        if t == "WP" and vistos:
            k = min(range(len(vistos)), key=lambda i: math.dist((vistos[i].x, vistos[i].y), (x, y)))
            if math.dist((vistos[k].x, vistos[k].y), (x, y)) <= 1.5 * junto and vistos[k].es_toma():
                intemperie.add(k)
    formas: list[tuple[_Circulo, str]] = []
    for k, c in enumerate(vistos):
        if c.es_toma():
            nombre = INTEMPERIE if k in intemperie else "TOMA SUELTA"
        elif (nombre := next((n for f, n in formas if f.igual(c)), None)) is None:
            formas.append((c, nombre := f"dibujo suelto {_huella(c)}"))
        poner(_bloque(doc, nombre, c.lineas, [1, *c.adentro], c.letras), c.x, c.y, c.r)

    # Apagadores: una S junto a su raya. «3A» al lado dice que es de tres vías.
    r = np.array(rayas).reshape(-1, 4)
    eses = []
    for t, x, y in textos:
        if t == "S" and len(r) and np.min(np.hypot(*(np.clip([x, y], np.minimum(r[:, :2], r[:, 2:]), np.maximum(r[:, :2], r[:, 2:])) - [x, y]).T)) <= junto:
            if all(math.dist((x, y), o) > 0.1 * junto for o in eses):
                eses.append((x, y))
    tres = set()
    for t, x, y in textos:
        if TRES_VIAS.fullmatch(t) and eses:
            k = min(range(len(eses)), key=lambda i: math.dist(eses[i], (x, y)))
            if math.dist(eses[k], (x, y)) <= 2.5 * junto:
                tres.add(k)
    for k, (x, y) in enumerate(eses):
        nombre = "APAGADOR SUELTO 3 VIAS" if k in tres else "APAGADOR SUELTO"
        poner(_bloque(doc, nombre, [(0.6, -1, 0.6, 1)], [], "S"), x, y, 0.1 / metros)

    # El tablero es la caja junto a su nombre: el mismo que llevan los circuitos, como TA en «TA/ 5». La que encierra ese rótulo no es.
    flechas = [(x, y) for t, x, y in textos if TABLERO.match(t)]
    cajas = [c for c in cajas if all(math.dist(c, q) * metros > 0.1 for q in flechas)]
    nombres = {q[1] for t, _, _ in textos if (q := TABLERO.match(t))}
    for t, x, y in textos:
        if t in nombres and cajas:
            a = min(cajas, key=lambda c: math.dist(c, (x, y)))
            if math.dist(a, (x, y)) <= 1.5 * junto:
                poner(_bloque(doc, "TABLERO SUELTO", [(-1, -0.5, 1, -0.5), (1, -0.5, 1, 0.5), (1, 0.5, -1, 0.5), (-1, 0.5, -1, -0.5), (-1, -0.5, 1, 0.5)], []), *a, 0.2 / metros)
