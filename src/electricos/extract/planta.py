"""Reconoce recintos, aberturas y muebles de una planta. Propone; una persona confirma.

Un muro son dos líneas paralelas a la distancia de un espesor real. Las capas ayudan cuando sus nombres lo permiten;
si no, se busca en todas las líneas. Un recinto es lo que queda encerrado al tapar puertas, ventanas y vanos.
Todas las medidas internas están en metros, con el eje Y hacia arriba.
"""
import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field, replace

import numpy as np
import shapely
from ezdxf import bbox
from ezdxf.document import Drawing
from ezdxf.entities import DXFEntity, Insert
from shapely import LineString, MultiPolygon, Point, Polygon

from electricos.extract import muebles as formas_de_mueble
from electricos.extract.mapeo import Mapeo, cargar
from electricos.ingest.geometria import ANCHO_PUERTA_M, es_abatimiento

# Umbrales provisionales, en metros: se ajustan con los planos reales, nunca con los reservados.
ESPESOR = (0.07, 0.32)
GIRO_MAX = math.radians(1.5)
VANO = (0.5, 2.6)
ANCHO_DE_PASO = 2.0
RINCON_M2 = (1.0, 2.5)  # lo que cabe en un rincón de un cuarto y en la ducha de un baño
JAMBA_M = 0.2
VANO_DE_PASO = 1.4  # hasta este ancho separa recintos aunque uno no tenga nombre, si las capas dicen cuáles son muros
VESTIBULO = (3.0, 3.0)  # m² y largo: más grande, o más largo, es un pasillo
AREA = (0.5, 400.0)
ANCHO_MINIMO = 0.5
MAX_SEGMENTOS = 40_000
PROFUNDIDAD = 6
CURVAS = ("ARC", "CIRCLE", "ELLIPSE", "SPLINE")
EJE = re.compile("center|dashdot|phantom|divide|eje", re.I)  # tipos de línea que no son muros


class PlantaMuyGrande(Exception):
    pass


@dataclass
class Segmentos:
    """Líneas rectas del plano; cada una recuerda de qué entidad del archivo viene."""

    puntos: list[tuple[float, float, float, float]] = field(default_factory=list)
    clase: list[str | None] = field(default_factory=list)  # la de su capa o su bloque
    handle: list[str] = field(default_factory=list)
    trazo: list[int] = field(default_factory=list)  # de cuál trazo sale, o -1


@dataclass
class Arco:
    centro: tuple[float, float]
    puntas: tuple[tuple[float, float], tuple[float, float]]
    handle: str
    media: bool = False  # dibujada a medio abrir: la bisagra es aproximada
    hoja: tuple[bool, bool] = (False, False)  # si hay una línea de la bisagra a cada punta: es la hoja abierta


@dataclass
class Rotulo:
    tipo: str
    x: float
    y: float
    handle: str


@dataclass
class MuebleVisto:
    tipo: str
    x: float
    y: float
    giro: float
    handle: str
    metodo: str = "nombre del bloque"
    zona: Polygon | None = None  # lo que ocupa, si se reconoció por su forma


@dataclass
class RecintoVisto:
    poligono: Polygon
    tipos: list[str]
    exterior: bool
    confianza: float
    metodo: str
    handles: list[str]


@dataclass
class AberturaVista:
    tipo: str  # puerta, ventana o vano
    a: tuple[float, float]
    b: tuple[float, float]
    bisagra: tuple[float, float] | None
    confianza: float
    metodo: str
    handles: list[str]


@dataclass
class Vista:
    recintos: list[RecintoVisto]
    aberturas: list[AberturaVista]
    muebles: list[MuebleVisto]
    sin_contorno: list[Rotulo]  # nombres escritos fuera de todo recinto encontrado
    muros_por_capa: bool
    rayas: list[tuple[float, float, float, float]] = field(default_factory=list)  # las líneas rectas, para buscar muebles sin nombre


# ---------------------------------------------------------------- lectura de entidades

def _recorrer(entidades, capa: str | None, clase: str | None, handle: str | None, nivel: int
              ) -> Iterator[tuple[DXFEntity, str, str | None, str, bool]]:
    """(entidad, capa, clase del bloque, handle del modelo, está dentro de un bloque), con los bloques abiertos."""
    m = cargar()
    for e in entidades:
        propia = e.dxf.get("layer", "0")
        efectiva = capa if capa is not None and propia == "0" else propia
        h = handle or e.dxf.handle or "0"
        if isinstance(e, Insert):
            yield e, efectiva, clase, h, handle is not None
            if nivel < PROFUNDIDAD:
                c = clase or m.bloque(e.dxf.name)
                try:
                    dentro = [v for parte in (e.multi_insert() if e.mcount > 1 else (e,)) for v in parte.virtual_entities()]
                except Exception:  # un bloque dañado no detiene la lectura
                    continue
                yield from _recorrer(dentro, efectiva, c, h, nivel + 1)
                yield from ((a, efectiva, c, h, True) for a in e.attribs)
        else:
            yield e, efectiva, clase, h, handle is not None


def _tipo_de_linea(e: DXFEntity, capa: str, doc: Drawing) -> str:
    propio = e.dxf.get("linetype", "BYLAYER")
    if propio.upper() == "BYLAYER" and doc.layers.has_entry(capa):
        propio = doc.layers.get(capa).dxf.get("linetype", "")
    return propio


def _vertices(e: DXFEntity) -> list[tuple[float, float]]:
    match e.dxftype():
        case "LINE":
            return [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
        case "LWPOLYLINE" | "POLYLINE":
            if e.dxftype() == "POLYLINE" and not e.is_2d_polyline:
                return []
            if e.has_arc:
                return [(v.x, v.y) for p in e.virtual_entities() for v in
                        (p.flattening(0.01 * p.dxf.radius) if p.dxftype() == "ARC" else (p.dxf.start, p.dxf.end))]
            v = [(p[0], p[1]) for p in e.get_points("xy")] if e.dxftype() == "LWPOLYLINE" else \
                [(p.x, p.y) for p in e.points()]
            return v + v[:1] if e.is_closed else v
        case "ARC":
            return [(v.x, v.y) for v in e.flattening(0.01 * e.dxf.radius)]
    return []


def _curva(e: DXFEntity) -> list[tuple[float, float]]:
    """Una curva con pocos puntos, para comparar formas."""
    if e.dxftype() == "SPLINE":
        v = e.construction_tool().approximate(24)
    elif e.dxftype() == "ELLIPSE":
        v = e.vertices(np.linspace(e.dxf.start_param, e.dxf.end_param + (math.tau if e.dxf.end_param <= e.dxf.start_param else 0), 33))
    else:
        a, b = (0, 360) if e.dxftype() == "CIRCLE" else (e.dxf.start_angle, e.dxf.end_angle)
        v = e.vertices(np.linspace(a, b + (360 if b <= a else 0), 33))
    return [(p.x, p.y) for p in v]


def _puede_ser_mueble(e: DXFEntity, capa: str, clase: str | None, m: Mapeo) -> bool:
    return clase is None and e.dxftype() in ("LINE", "LWPOLYLINE", "POLYLINE", *CURVAS) and not m.capa_electrica(capa)


def trazos_de(doc: Drawing) -> list[tuple[list[tuple[float, float]], bool]]:
    """Todo lo dibujado que podría ser parte de un mueble, en las unidades del archivo: (puntos, es un círculo)."""
    m, salida = cargar(), []
    for e, capa, clase, _, _ in _recorrer(doc.modelspace(), None, None, None, 0):
        try:
            if _puede_ser_mueble(e, capa, clase, m) and len(v := _curva(e) if e.dxftype() in CURVAS else _vertices(e)) >= 2:
                salida.append((v, e.dxftype() == "CIRCLE"))
        except (AttributeError, ValueError, ArithmeticError):
            continue
    return salida


def _a_medio_abrir(e: DXFEntity, f: float) -> Arco | None:
    """Una puerta dibujada con un arco que no es de 90 grados: la bisagra es la esquina recta entre sus dos puntas."""
    if not 40 <= (e.dxf.end_angle - e.dxf.start_angle) % 360 <= 100:
        return None
    a, b, c = ((p.x, p.y) for p in (e.start_point, e.end_point, e.ocs().to_wcs(e.dxf.center)))
    if not ANCHO_PUERTA_M[0] <= math.dist(a, b) / math.sqrt(2) * f <= ANCHO_PUERTA_M[1]:
        return None
    medio, mitad = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), ((b[0] - a[0]) / 2, (b[1] - a[1]) / 2)
    bisagra = min(((medio[0] - s * mitad[1], medio[1] + s * mitad[0]) for s in (-1, 1)), key=lambda q: math.dist(q, c))
    return Arco(bisagra, (a, b), "", True)


def _leer(doc: Drawing, f: float, caja: tuple[float, float, float, float], m: Mapeo):
    """Todo lo útil dentro de `caja` (unidades del archivo), en metros desde su esquina inferior izquierda."""
    x0, y0, x1, y1 = caja

    def dentro(x: float, y: float) -> bool:
        return x0 <= x <= x1 and y0 <= y <= y1

    def met(x: float, y: float) -> tuple[float, float]:
        return (x - x0) * f, (y - y0) * f

    seg, arcos, rotulos, muebles = Segmentos(), [], [], []
    medias: list[Arco] = []
    contornos: list[tuple[Polygon, str]] = []
    hojas: list[tuple[float, float, float, float]] = []
    de_trazo: list[str] = []
    trazos: list[tuple[list[tuple[float, float]], bool]] = []  # todo lo dibujado que podría ser parte de un mueble
    cache = bbox.Cache()
    for e, capa, clase, handle, en_bloque in _recorrer(doc.modelspace(), None, None, None, 0):
        tipo = e.dxftype()
        try:
            n_trazo = -1
            if _puede_ser_mueble(e, capa, clase, m):
                v = _curva(e) if tipo in CURVAS else _vertices(e)
                if len(v) >= 2 and dentro(*v[0]):
                    n_trazo = len(trazos)
                    de_trazo.append(handle)
                    trazos.append(([met(*p) for p in v], tipo == "CIRCLE"))
            if tipo in ("TEXT", "MTEXT", "ATTRIB"):
                texto = e.plain_text()
                if (r := m.recinto(texto)) and clase is None:
                    c = bbox.extents([e], fast=True, cache=cache)
                    p = c.center if c.has_data else e.dxf.insert
                    if dentro(p.x, p.y):
                        rotulos.append(Rotulo(r, *met(p.x, p.y), handle))
            elif isinstance(e, Insert):
                t = m.bloque(e.dxf.name)
                if t and t not in ("puerta", "ventana") and not en_bloque:
                    c = bbox.extents([e], fast=True, cache=cache)
                    if c.has_data and dentro(c.center.x, c.center.y):
                        muebles.append(MuebleVisto(t, *met(c.center.x, c.center.y), round(e.dxf.rotation % 360, 1), handle))
            elif tipo == "ARC" and es_abatimiento(e) and ANCHO_PUERTA_M[0] <= e.dxf.radius * f <= ANCHO_PUERTA_M[1]:
                if clase not in (None, "puerta"):
                    continue
                c, a, b = e.ocs().to_wcs(e.dxf.center), e.start_point, e.end_point  # las puertas espejadas usan OCS
                if dentro(c.x, c.y):
                    arcos.append(Arco(met(c.x, c.y), (met(a.x, a.y), met(b.x, b.y)), handle))
            elif tipo == "ARC" and clase in (None, "puerta") and not m.capa_electrica(capa) and (arco := _a_medio_abrir(e, f)):
                if dentro(*arco.centro):
                    medias.append(Arco(met(*arco.centro), (met(*arco.puntas[0]), met(*arco.puntas[1])), handle, True))
            elif v := _vertices(e):
                if not dentro(*v[0]):
                    continue
                v = [met(*p) for p in v]
                k = "ignorar" if EJE.search(_tipo_de_linea(e, capa, doc)) else m.capa(capa)
                hojas += [(*a, *b) for a, b in zip(v, v[1:], strict=False)
                          if ANCHO_PUERTA_M[0] * 0.8 <= math.dist(a, b) <= ANCHO_PUERTA_M[1] * 1.1]
                # Un contorno cerrado puede ser una terraza o una cochera, sin muros.
                if len(v) >= 4 and math.dist(v[0], v[-1]) < 0.02 and clase is None:
                    p = Polygon(v)
                    if p.is_valid and AREA[0] < p.area < AREA[1]:
                        contornos.append((p, handle))
                if clase == "ventana" or (clase is None and k == "ventanas"):
                    k = "ventanas"
                elif clase is not None:  # puertas y muebles no son muros
                    continue
                for a, b in zip(v, v[1:], strict=False):
                    if math.dist(a, b) >= 0.04:
                        seg.puntos.append((*a, *b))
                        seg.clase.append(k)
                        seg.handle.append(handle)
                        seg.trazo.append(n_trazo)
        except (AttributeError, ValueError, ArithmeticError):  # una entidad dañada no detiene la lectura
            continue
    if (arcos or medias) and hojas:
        h = np.array(hojas)
        for arco in arcos + medias:
            d = [np.hypot(h[:, k] - q[0], h[:, k + 1] - q[1]) < (0.12 if arco.media else 0.07) for q in (arco.centro, *arco.puntas) for k in (0, 2)]
            arco.hoja = tuple(bool(((d[0] & d[2 * n + 1]) | (d[1] & d[2 * n])).any()) for n in (1, 2))
    arcos += [a for a in medias if any(a.hoja)]  # sin la hoja, puede ser cualquier curva
    # Una hoja abierta junto a un muro parece un renglón más: no es parte de la casa.
    abiertas = [LineString([a.centro, p]).buffer(0.12) for a in medias for p, h_ in zip(a.puntas, a.hoja, strict=True) if h_]
    for k, q in enumerate(seg.puntos):
        if seg.clase[k] is None and ANCHO_PUERTA_M[0] * 0.8 <= math.dist(q[:2], q[2:]) <= ANCHO_PUERTA_M[1] and any(z.contains(LineString([q[:2], q[2:]])) for z in abiertas):
            seg.clase[k] = "ignorar"
    ocupado = [shapely.box(x - 0.3, y - 0.3, x + 0.3, y + 0.3) for x, y in ((q.x, q.y) for q in muebles)]
    dibujados = set()
    for s in formas_de_mueble.buscar(trazos):
        c = s.zona.centroid
        if any(q.tipo == s.tipo and s.zona.intersects(o) for q, o in zip(muebles, ocupado, strict=False)):
            continue  # el mismo mueble, ya reconocido por el nombre de su bloque
        muebles.append(MuebleVisto(s.tipo, c.x, c.y, 0.0, de_trazo[s.piezas[0]] if s.piezas else "0", "forma dibujada", s.zona))
        zona = s.zona.buffer(0.03)  # la ventana que toca el mueble no es parte de él
        dibujados.update(k for k in s.piezas if zona.covers(LineString(trazos[k][0])))
    for k, t in enumerate(seg.trazo):
        if t in dibujados and seg.clase[k] is None:
            seg.clase[k] = "ignorar"  # las almohadas de una cama no son un muro
    return seg, arcos, rotulos, muebles, contornos


# ---------------------------------------------------------------- muros

def _franjas(p: np.ndarray, traslape: float, sin_renglones: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Cada par de líneas paralelas a distancia de muro: (rectángulo entre ambas, espesor, largo).

    Con `sin_renglones` se descartan las líneas que tienen otra igual de cerca a cada lado: tablas, achurados y ejes.
    """
    if len(p) > MAX_SEGMENTOS:
        raise PlantaMuyGrande
    lineas = shapely.linestrings(p.reshape(-1, 2, 2))
    i, j = shapely.STRtree(lineas).query(lineas, predicate="dwithin", distance=ESPESOR[1])
    i, j = i[i < j], j[i < j]
    a, d = p[:, :2], p[:, 2:] - p[:, :2]
    largo = np.hypot(*d.T)
    u = d / largo[:, None]
    # La línea más larga de cada par es la referencia.
    cambia = largo[i] < largo[j]
    i, j = np.where(cambia, j, i), np.where(cambia, i, j)
    paralelas = np.abs(u[i, 0] * u[j, 1] - u[i, 1] * u[j, 0]) < math.sin(GIRO_MAX)
    i, j = i[paralelas], j[paralelas]
    n = np.stack([-u[i, 1], u[i, 0]], 1)
    sep = np.einsum("ij,ij->i", a[j] + d[j] / 2 - a[i], n)
    t1, t2 = (np.einsum("ij,ij->i", q - a[i], u[i]) for q in (a[j], a[j] + d[j]))
    desde, hasta = np.maximum(np.minimum(t1, t2), 0), np.minimum(np.maximum(t1, t2), largo[i])
    vale = (np.abs(sep) >= ESPESOR[0]) & (np.abs(sep) <= ESPESOR[1]) & (hasta - desde >= traslape)
    if sin_renglones:
        lado = np.sign(u[:, 0] * 1.0 + u[:, 1] * 1e-3)  # el mismo sentido para todas las líneas de una dirección
        comun = hasta - desde
        cerca = (np.abs(sep) >= 0.03) & (comun > 0)
        firmada = np.round(sep * lado[i] / 0.005).astype(int)
        vecinas = defaultdict(Counter)  # cuánto de cada línea tiene otra a esa distancia
        for a_, b_, s_, t in zip(i[cerca], j[cerca], firmada[cerca], comun[cerca], strict=True):
            vecinas[a_][s_] += t
            vecinas[b_][-s_] += t
        renglon = np.zeros(len(p), bool)
        for k, seps in vecinas.items():
            minimo = largo[k] / 4  # un mueble pegado a la pared no la vuelve renglón
            renglon[k] = any(t > minimo and seps[-s_ - 1] + seps[-s_] + seps[-s_ + 1] > minimo for s_, t in list(seps.items()))
        vale &= ~(renglon[i] | renglon[j])
    i, sep, desde, hasta, n = i[vale], sep[vale, None], desde[vale, None], hasta[vale, None], n[vale]
    q1, q2 = a[i] + u[i] * desde, a[i] + u[i] * hasta
    rect = np.stack([q1, q2, q2 + n * sep, q1 + n * sep], 1)
    return shapely.polygons(rect), np.abs(sep[:, 0]), (hasta - desde)[:, 0]


def _cerrar(g, r: float):
    """Rellena ranuras y esquinas de hasta 2r de ancho."""
    return g.buffer(r, join_style="mitre", mitre_limit=2).buffer(-r, join_style="mitre", mitre_limit=2)


def _unir(franjas: np.ndarray):
    """Une las franjas y agrega el cuadro de cada esquina, donde dos muros se encuentran."""
    if not len(franjas):
        return MultiPolygon()
    q = shapely.get_coordinates(franjas).reshape(-1, 5, 2)[:, :4]
    u = q[:, 1] - q[:, 0]
    u /= np.hypot(*u.T)[:, None]
    mas = u * (ESPESOR[1] + 0.02)
    largas = shapely.polygons(np.stack([q[:, 0] - mas, q[:, 1] + mas, q[:, 2] + mas, q[:, 3] - mas], 1))
    i, j = shapely.STRtree(largas).query(largas, predicate="intersects")
    cruzan = (i < j) & (np.abs(u[i, 0] * u[j, 1] - u[i, 1] * u[j, 0]) > 0.3)
    i, j = i[cruzan], j[cruzan]
    esquinas = shapely.intersection(largas[i], largas[j])
    # La esquina debe tocar los dos muros; si no, son muros que solo apuntan uno al otro.
    toca = (shapely.distance(esquinas, franjas[i]) < 0.02) & (shapely.distance(esquinas, franjas[j]) < 0.02)
    return _cerrar(shapely.union_all([*franjas, *esquinas[toca]]), ESPESOR[1] / 2)


def _partes(g) -> list[Polygon]:
    return [p for p in shapely.get_parts(g) if isinstance(p, Polygon) and not p.is_empty]


def _muros(seg: Segmentos, amueblado: list[Point] | None = None, jambas: list[tuple[float, float]] | None = None) -> tuple[MultiPolygon | Polygon, bool]:
    p = np.array(seg.puntos).reshape(-1, 4)
    clase = np.array(seg.clase, dtype=object)
    de_muro = p[(clase == "muros") | (clase == "ventanas")]
    if (clase == "muros").any():
        franjas, _, _ = _franjas(de_muro, 0.03, False)
        muros = _unir(franjas)
        if sum(x.length for x in shapely.linestrings(p[clase == "muros"].reshape(-1, 2, 2))) > 10 and not muros.is_empty:
            return muros, True
    franjas, espesor, largo = _franjas(p[clase != "ignorar"], 0.03, True)
    if not len(franjas):
        return MultiPolygon(), False
    # Los muros de una casa repiten uno o dos espesores; los muebles y las tablas, otros. Se miden en el conjunto
    # conectado más largo que va en dos direcciones.
    clave = np.round(espesor / 0.01).astype(int)
    largas = shapely.buffer(franjas, ESPESOR[1] / 2)
    conjunto = shapely.STRtree(partes := _partes(shapely.union_all(largas))).nearest(shapely.centroid(franjas))
    lados = shapely.get_coordinates(franjas).reshape(-1, 5, 2)
    u = lados[:, 1] - lados[:, 0]
    giro = np.degrees(np.arctan2(u[:, 1], u[:, 0])) % 180
    puntaje = {}
    for k in range(len(partes)):
        suyos = (conjunto == k) & (largo >= 0.6)
        if suyos.any():
            principal = giro[suyos][np.argmax(largo[suyos])]
            cruzado = np.abs((giro[suyos] - principal + 90) % 180 - 90) > 45
            if menor := min(largo[suyos][cruzado].sum(), largo[suyos][~cruzado].sum()):
                puntaje[k] = menor
    # Donde hay camas y baños está la casa: el marco de la lámina o un detalle pueden tener más líneas. Un sillón suelto tiene pocas.
    con_muebles = {k: v for k, v in puntaje.items() if any(partes[k].distance(q) < 1.5 for q in amueblado or [])}
    if con_muebles:
        elegidos = [k for k, v in con_muebles.items() if v >= 0.4 * max(con_muebles.values())]
    else:
        elegidos = [max(puntaje, key=puntaje.get)] if puntaje else []
    casa = np.isin(conjunto, elegidos) & (largo >= 0.6) if elegidos else None
    if casa is None:
        return MultiPolygon(), False
    peso = Counter()
    for k, v in zip(clave[casa], largo[casa], strict=True):
        peso[int(k)] += v
    suave = {k: peso[k - 1] + peso[k] + peso[k + 1] for k in peso}
    limite = max(suave.values(), default=0) * 0.15
    buenos = {k + d for k, v in suave.items() if v >= limite for d in (-1, 0, 1)}
    bien = np.isin(clave, list(buenos))
    franjas, largo = franjas[bien], largo[bien]
    # Un tramo corto solo cuenta si continúa un muro.
    firme = shapely.union_all(franjas[largo >= 0.3])
    franjas = franjas[(largo >= 0.3) | (shapely.distance(franjas, firme) < 0.02)]
    return _completar(_unir(franjas), p[clase != "ignorar"], buenos, jambas or []), False


def _completar(muros, p: np.ndarray, espesores: set[int], jambas: list[tuple[float, float]]):
    """Agrega los tramos que siguen un muro y que un mueble pegado hizo parecer renglones.

    Siguen un muro por las dos puntas, o por una si en la otra terminan en una puerta.
    """
    franjas, espesor, _ = _franjas(p, 0.08, False)
    franjas = franjas[np.isin(np.round(espesor / 0.01).astype(int), list(espesores))]
    if not len(franjas) or muros.is_empty:
        return muros
    lineas = np.concatenate([p, p[:, [2, 3, 0, 1]]])
    puestas: list[Polygon] = []
    for _ in range(3):  # un tramo agregado puede ser el que sigue el próximo
        franjas = franjas[shapely.area(shapely.difference(franjas, muros)) > 0.3 * shapely.area(franjas)]
        if not len(franjas):
            break
        q = shapely.get_coordinates(franjas).reshape(-1, 5, 2)[:, :4]
        u, n = q[:, 1] - q[:, 0], q[:, 3] - q[:, 0]
        largo, ancho = np.hypot(*u.T), np.hypot(*n.T)
        u, n = u / largo[:, None], n / ancho[:, None]
        cerca = muros.buffer(0.005)
        shapely.prepare(cerca)
        sigue = [shapely.contains(cerca, shapely.points(np.stack([a + s * 0.05 * u + 0.015 * n, b + s * 0.05 * u - 0.015 * n], 1))).all(1)
                 for a, b, s in ((q[:, 0], q[:, 3], -1), (q[:, 1], q[:, 2], 1))]
        nueva = shapely.union_all(puestas).buffer(0.02) if puestas else Polygon()
        bien = np.zeros(len(franjas), bool)
        for k in np.flatnonzero(sigue[0] | sigue[1]):
            if largo[k] < 2 * ancho[k] and not nueva.intersects(franjas[k]):  # un cuadrito solo cuenta si remata el tramo agregado
                continue
            libre = None if sigue[0][k] and sigue[1][k] else (q[k, 1], q[k, 2]) if sigue[0][k] else (q[k, 0], q[k, 3])
            bien[k] = libre is None or (bool((np.abs(lineas - np.concatenate(libre)).max(1) < 0.03).any())
                                        and any(math.dist((libre[0] + libre[1]) / 2, x) < 0.25 for x in jambas))
        franjas = franjas[bien]
        if not len(franjas):
            break
        # Varios tramos lado a lado sí son renglones: un piso o una tabla entre dos muros.
        i, j = shapely.STRtree(franjas).query(franjas, predicate="dwithin", distance=0.02)
        junto = shapely.length(shapely.intersection(shapely.buffer(franjas[i], 0.02), shapely.boundary(franjas[j])))
        igual = shapely.area(shapely.intersection(franjas[i], franjas[j])) > 0.5 * np.minimum(shapely.area(franjas[i]), shapely.area(franjas[j]))
        solas = np.setdiff1d(np.arange(len(franjas)), i[(i != j) & ~igual & (junto > np.maximum(0.6 * largo[bien][i], 0.35))])
        if not len(solas):
            break
        puestas += list(franjas[solas])
        muros = _cerrar(shapely.union_all([muros, *franjas[solas]]), 0.02)
        franjas, espesor, _ = _franjas(p, 0.08, False)
        franjas = franjas[np.isin(np.round(espesor / 0.01).astype(int), list(espesores))]
    return muros


# ---------------------------------------------------------------- aberturas

def _puertas(arcos: list[Arco], muros) -> list[AberturaVista]:
    """El arco toca el muro en la bisagra y en el lado donde cierra; la otra punta es la hoja abierta."""
    cerca = muros.buffer(0.05)
    shapely.prepare(cerca)
    puertas = []
    for k, arco in enumerate(arcos):
        c = np.array(arco.centro)
        otras = [q for i, o in enumerate(arcos) if i != k for q in o.puntas]

        def puntaje(punta, c=c, otras=otras) -> float:
            u = (np.array(punta) - c) / math.dist(punta, c)
            lado = np.array([-u[1], u[0]]) * 0.05
            adelante = [np.array(punta) + u * 0.08 + s * lado for s in (-1, 1)]
            atras = [c - u * 0.08 + s * lado for s in (-1, 1)]
            jambas = max(cerca.intersects(Point(q)) for q in adelante) + max(cerca.intersects(Point(q)) for q in atras)
            doble = any(math.dist(punta, q) < 0.08 for q in otras)  # dos hojas que se encuentran
            medio = Point(*(c + np.array(punta)) / 2)
            return jambas + doble - 2 * muros.contains(medio) - 0.1 * min(1, Point(punta).distance(muros))
        # La punta con la hoja dibujada es la abierta: cierra en la otra.
        puntos = [puntaje(q) + 1.5 * (arco.hoja[1 - k] and not arco.hoja[k]) for k, q in enumerate(arco.puntas)]
        n, cierre = max(zip(puntos, arco.puntas, strict=True))
        if n > 0.5:
            puertas.append(AberturaVista("puerta", arco.centro, tuple(cierre), arco.centro, 0.9 if n > 1.5 else 0.7,
                                         "arco a medio abrir" if arco.media else "arco de abatimiento", [arco.handle]))
    return puertas


def _ajustar(puertas: list[AberturaVista], muros) -> None:
    """Una puerta a medio abrir se lleva al hueco del muro que le queda encima."""
    if not any(p.metodo == "arco a medio abrir" for p in puertas):
        return
    huecos = _vanos(muros, [])
    for p in puertas:
        linea = LineString([p.a, p.b])
        cerca = [(d, k) for k, v in enumerate(huecos) if (d := linea.hausdorff_distance(LineString([v.a, v.b]))) < 0.35]
        if p.metodo == "arco a medio abrir" and cerca:
            v = huecos[min(cerca)[1]]
            p.a, p.b = (v.a, v.b) if math.dist(p.a, v.a) < math.dist(p.a, v.b) else (v.b, v.a)
            p.a, p.b = (tuple(map(float, q)) for q in (p.a, p.b))
            p.bisagra = p.a


def _puntas_de_muro(muros) -> Iterator[tuple[np.ndarray, np.ndarray, float]]:
    """Donde un muro termina: (centro del borde, dirección hacia afuera, espesor)."""
    for parte in _partes(muros.simplify(0.015)):
        for n, anillo in enumerate((parte.exterior, *parte.interiors)):
            v = np.array(anillo.coords)[:-1]
            if not anillo.is_ccw:
                v = v[::-1]
            if n:
                v = v[::-1]  # el muro siempre queda a la izquierda
            for i in range(len(v)):
                a, b, c, d = v[i - 1], v[i], v[(i + 1) % len(v)], v[(i + 2) % len(v)]
                w = math.dist(b, c)
                if not ESPESOR[0] * 0.8 <= w <= ESPESOR[1] * 1.1:
                    continue
                u = (c - b) / w
                sale = np.array([u[1], -u[0]])
                # Los dos bordes vecinos retroceden: es una punta y no una esquina.
                if np.dot(a - b, sale) < -0.03 and np.dot(d - c, sale) < -0.03:
                    yield (b + c) / 2, sale, w


def _vanos(muros, cerradas: list[AberturaVista]) -> list[AberturaVista]:
    """Pasos sin puerta: una punta de muro que mira a otro muro cercano."""
    cierres = shapely.union_all([LineString([p.a, p.b]).buffer(0.2) for p in cerradas])
    vistos: list[LineString] = []
    vanos = []
    puntas = list(_puntas_de_muro(muros))
    for centro, sale, _ in puntas:
        rayo = LineString([centro + sale * 0.02, centro + sale * VANO[1]])
        choque = rayo.intersection(muros)
        if choque.is_empty:
            continue
        largo = Point(centro).distance(choque)
        fin = centro + sale * largo
        linea = LineString([centro, fin])
        if not VANO[0] <= largo <= VANO[1] or linea.intersection(cierres).length > 0.3 * largo:
            continue
        if any(linea.hausdorff_distance(o) < 0.15 for o in vistos):
            continue
        vistos.append(linea)
        enfrentadas = any(math.dist(fin, otra) < 0.08 for otra, _, _ in puntas)
        vanos.append(AberturaVista("vano", tuple(centro), tuple(fin), None, 0.7 if enfrentadas else 0.5,
                                   "espacio entre dos muros", []))
    return vanos


def _con_caras(vidrio: np.ndarray, rayas: np.ndarray) -> bool:
    """El vidrio puede ser un poco más corto que las caras del muro: queda entre las dos."""
    a, u = vidrio[:2], vidrio[2:] - vidrio[:2]
    n = math.hypot(*u)
    u = u / n
    t = np.sort(np.stack([(rayas[:, :2] - a) @ u, (rayas[:, 2:] - a) @ u], 1), 1)
    lejos = np.stack([(rayas[:, k:k + 2] - a) @ np.array([-u[1], u[0]]) for k in (0, 2)], 1)
    bien = (np.abs(lejos[:, 0] - lejos[:, 1]) < 0.02) & (t[:, 0] < 0.05) & (t[:, 1] > n - 0.05) & (np.abs(t[:, 1] - t[:, 0] - n) < 0.25)
    d = np.unique(np.round(lejos[bien, 0], 2))
    return any(x <= -0.03 and y >= 0.03 and y - x <= ESPESOR[1] for x in d for y in d)


def _ventanas(seg: Segmentos, muros, puertas: list[AberturaVista]) -> list[AberturaVista]:
    """Tres o más líneas paralelas dentro del espesor de un muro, o lo que diga la capa o el bloque."""
    p = np.array(seg.puntos).reshape(-1, 4)
    clase = np.array(seg.clase, dtype=object)
    grupos: list[tuple[np.ndarray, list[str], float, str]] = []
    if (clase == "ventanas").any():
        ids = np.flatnonzero(clase == "ventanas")
        metodo, confianza = "capa o bloque", 0.9
        areas = shapely.union_all(shapely.buffer(shapely.linestrings(p[ids].reshape(-1, 2, 2)), 0.04))
        for zona in _partes(areas):
            dentro = ids[shapely.intersects(zona, shapely.linestrings(p[ids].reshape(-1, 2, 2)))]
            grupos.append((p[dentro], [seg.handle[i] for i in dentro], confianza, metodo))
    else:
        ids = np.flatnonzero(clase != "ignorar")
        q = p[ids]
        largo = np.hypot(q[:, 2] - q[:, 0], q[:, 3] - q[:, 1])
        ids = ids[(largo >= 0.35) & (largo <= 4)]
        firmas = defaultdict(list)  # líneas de igual largo, giro y centro a lo largo del muro
        for i in ids:
            x0, y0, x1, y1 = p[i]
            if (x1, y1) < (x0, y0):
                x0, y0, x1, y1 = x1, y1, x0, y0
            n = math.dist((x0, y0), (x1, y1))
            u = ((x1 - x0) / n, (y1 - y0) / n)
            clave = round(n, 1), round(math.degrees(math.atan2(u[1], u[0])) / 2), round((x0 * u[0] + y0 * u[1]) / 0.1)
            firmas[clave].append((i, x0 * -u[1] + y0 * u[0]))
        for lista in firmas.values():
            lista.sort(key=lambda t: t[1])
            grupo = [lista[0]]
            for item in [*lista[1:], (None, math.inf)]:
                if item[1] - grupo[0][1] <= ESPESOR[1]:
                    grupo.append(item)
                    continue
                indices = [t[0] for t in grupo]
                distintas = len({round(t[1], 2) for t in grupo})
                if distintas >= 3 or distintas == 2 and _con_caras(p[indices[0]], p[ids]):
                    grupos.append((p[indices], [seg.handle[i] for i in indices], 0.7, "líneas paralelas en el muro"))
                grupo = [item]
    salida = []
    for lineas, handles, confianza, metodo in grupos:
        puntos = shapely.multipoints(lineas.reshape(-1, 2))
        marco = puntos.minimum_rotated_rectangle
        if not isinstance(marco, Polygon):
            continue
        v = np.array(marco.exterior.coords)
        w, h = math.dist(v[0], v[1]), math.dist(v[1], v[2])
        largo, ancho = max(w, h), min(w, h)
        if not (0.3 <= largo <= 6 and ancho <= ESPESOR[1] * 1.2) or not muros.buffer(0.05).intersects(marco):
            continue
        a, b = ((v[1] + v[2]) / 2, (v[0] + v[3]) / 2) if w >= h else ((v[0] + v[1]) / 2, (v[2] + v[3]) / 2)
        if any(LineString([a, b]).distance(Point(q)) < 0.1 for o in puertas for q in [np.mean([o.a, o.b], 0)]):
            continue
        # Un tramo entre muros que siguen a ambos lados, no una mesa pegada a la pared.
        u = (b - a) / math.dist(a, b)
        if not all(muros.buffer(0.03).contains(Point(q)) for q in (a - u * 0.08, b + u * 0.08)):
            continue
        if any(LineString([a, b]).hausdorff_distance(LineString([o.a, o.b])) < 0.2 for o in salida):
            continue
        salida.append(AberturaVista("ventana", tuple(a), tuple(b), None, confianza, metodo, sorted(set(handles))))
    return salida


# ---------------------------------------------------------------- recintos

def _tapa(o: AberturaVista, muros) -> Polygon:
    """Cierra la abertura con el mismo espesor del muro, para que el recinto no tenga nichos."""
    a, b = np.array(o.a), np.array(o.b)
    u = (b - a) / math.dist(a, b)
    n = np.array([-u[1], u[0]])
    tramos = []
    for q in (a - u * 0.05, b + u * 0.05):
        corte = shapely.get_parts(LineString([q - n * 2 * ESPESOR[1], q + n * 2 * ESPESOR[1]]).intersection(muros))
        if corte := [c for c in corte if isinstance(c, LineString) and c.distance(Point(q)) < 0.1]:
            c = np.array(min(corte, key=lambda c: c.distance(Point(q))).coords)
            tramos.append(sorted(float(np.dot(p - a, n)) for p in c[[0, -1]]))
    # Lo que comparten los dos lados: junto a una esquina, un lado corta el otro muro a lo largo.
    lados = (max(t[0] for t in tramos), min(t[1] for t in tramos)) if tramos else (0, 0)
    if not 0.02 <= lados[1] - lados[0] <= ESPESOR[1] * 1.1:
        lados = (-0.01, 0.01)
    a, b = a - u * 0.06, b + u * 0.06
    return Polygon([a + n * lados[0], b + n * lados[0], b + n * lados[1], a + n * lados[1]])


def _hasta_el_muro(o: AberturaVista, muros) -> AberturaVista:
    """Entre la puerta y la esquina suele haber un tramo tan corto que no se reconoce como muro. Sin él, el cuarto se escapa por ahí."""
    a, b = np.array(o.a), np.array(o.b)
    u = (b - a) / math.dist(a, b)
    puntas = []
    for q, s in ((a, -u), (b, u)):
        falta = LineString([q, q + s * JAMBA_M]).buffer(0.02, cap_style="flat").intersection(muros)
        lejos = 0.0 if falta.is_empty or Point(q).distance(falta) <= 0.06 else Point(q).distance(falta)
        puntas.append(tuple(q + s * lejos))
    return replace(o, a=puntas[0], b=puntas[1])


def _caras(muros, tapas: list) -> list[Polygon]:
    """Los huecos encerrados. Lo que quede suelto adentro (una isla, un mueble) no los parte."""
    # Una ranura mínima evita que dos muros que casi se tocan dejen escapar el recinto.
    todo = shapely.union_all([muros, *tapas]).buffer(0.01, join_style="mitre")
    caras = []
    for parte in _partes(todo):
        for hueco in parte.interiors:
            cara = Polygon(hueco).buffer(0.01, join_style="mitre")
            if AREA[0] <= cara.area <= AREA[1] and not cara.buffer(-ANCHO_MINIMO / 2).is_empty:
                caras.append(cara)
    # Un muro aislado que encierra algo dentro de otro recinto: se queda el de afuera.
    return [c for c in caras if not any(o is not c and o.contains(c) for o in caras)]


def _de_vestibulos(vanos: list[AberturaVista], puertas: list[AberturaVista], caras: list[Polygon], nombres, muebles: list[MuebleVisto]) -> dict[int, list[int]]:
    """Los pasos de un vestíbulo, con lo que hay a cada lado: un espacio chico y vacío, abierto a un solo ambiente, de donde salen las puertas de otros cuartos.

    No es un cuarto: es el rincón de la sala por donde se entra a ellos.
    """
    formas = list(enumerate(caras))
    pasos, entradas = [(v, recintos_de(v.a, v.b, formas)) for v in vanos], Counter(k for o in puertas for k in recintos_de(o.a, o.b, formas))
    salida = {}
    for k, cara in enumerate(caras):
        x0, y0, x1, y1 = cara.bounds
        if cara.area > VESTIBULO[0] or max(x1 - x0, y1 - y0) >= VESTIBULO[1] or entradas[k] < 2 or nombres(cara):
            continue
        suyos = [(v, otras) for v, otras in pasos if k in otras]
        if suyos and len({tuple(sorted(otras)) for _, otras in suyos}) == 1 and len(suyos[0][1]) == 2 and not any(cara.contains(Point(q.x, q.y)) for q in muebles):
            salida |= {id(v): otras for v, otras in suyos}
    return salida


def _que_separan(vanos: list[AberturaVista], muros, caras: list[Polygon], nombres, por_capa: bool, abiertos: dict[int, list[int]]) -> list[AberturaVista]:
    """Un paso separa dos recintos si a cada lado hay un nombre; si no, los dos lados son el mismo recinto.

    Se descartan primero los menos creíbles: los que no están entre dos puntas de muro, y los más anchos.
    Con capas de muros confiables, un paso angosto separa aunque un lado no tenga nombre (un pasillo, un clóset).
    Los pasos `abiertos` nunca separan: son los de un vestíbulo.
    """
    grupo = list(range(len(caras)))
    con_nombre = [bool(nombres(c)) for c in caras]

    def raiz(k: int) -> int:
        while grupo[k] != k:
            k = grupo[k]
        return k
    utiles = []
    for v in sorted(vanos, key=lambda v: (v.confianza, -math.dist(v.a, v.b))):
        linea = LineString([v.a, v.b])
        # Tan ancho y sin otra punta enfrente no es un paso: dos mesas de noche entre dos camas parecen un muro corto.
        vestibulo = id(v) in abiertos
        falso = vestibulo or v.confianza <= 0.5 and linea.length > ANCHO_DE_PASO
        tapa = _tapa(v, muros)
        juntas = abiertos[id(v)] if vestibulo else [k for k, c in enumerate(caras) if c.distance(tapa) < 0.05]
        if not falso and len(juntas) == 2:  # la ducha es parte del baño, y un rincón, del cuarto
            de = {t.tipo for k in juntas for t in nombres(caras[k])}
            falso = any(not nombres(caras[k]) and caras[k].area < (RINCON_M2[1] if de == {"bano"} else RINCON_M2[0]) for k in juntas)
        lados = list(dict.fromkeys(raiz(k) for k in juntas)) if falso else [raiz(k) for k, c in enumerate(caras) if c.distance(linea) < 0.05]
        if len(lados) == 2 and lados[0] != lados[1]:
            n = con_nombre[lados[0]] + con_nombre[lados[1]]
            if n < 2 and not (not vestibulo and por_capa and n and linea.length <= VANO_DE_PASO):
                grupo[lados[0]] = lados[1]
                con_nombre[lados[1]] = n > 0
                continue
        utiles.append(v)
    return utiles


ABIERTO_M2 = (6.0, 120.0)
DE_SALA = ("fregadero", "cocina", "sofa", "comedor")


def _abiertos(seg: Segmentos, muros, caras: list[Polygon], muebles: list[MuebleVisto]) -> list[Polygon]:
    """Los ambientes sin muros alrededor: donde hay una cocina o una sala, hasta la línea que marca el borde de la planta."""
    sueltos = [q for q in muebles if q.zona is not None and q.tipo in DE_SALA and not any(c.buffer(0.3).contains(Point(q.x, q.y)) for c in caras)]
    if not sueltos or not caras:
        return []
    p = np.array([q for q, k in zip(seg.puntos, seg.clase, strict=True) if k != "ignorar" and math.dist(q[:2], q[2:]) >= 2]).reshape(-1, 4)
    u = p[:, 2:] - p[:, :2]
    u = 0.1 * u / np.hypot(*u.T)[:, None]  # un poco más largas, para que las esquinas cierren
    bordes = shapely.linestrings(np.stack([p[:, :2] - u, p[:, 2:] + u], 1))
    lleno = shapely.union_all([muros, *caras]).buffer(0.02, join_style="mitre")
    zonas = [z for z in _partes(shapely.polygonize([shapely.union_all([*bordes, lleno.boundary])]))
             if z.area > 0.05 and not lleno.contains(z.representative_point())]
    gradas = [q.zona for q in muebles if q.tipo == "gradas" and q.zona is not None]

    def junto(a: Polygon, b: Polygon) -> float:
        return a.buffer(0.02).intersection(b.boundary).length
    salida: list[Polygon] = []
    for q in sueltos:
        punto = Point(q.x, q.y)
        if any(s.buffer(0.3).contains(punto) for s in salida):
            continue
        suya = min(zonas, key=lambda z: z.distance(punto), default=None)
        if suya is None or suya.distance(punto) > 0.5:
            continue
        if suya.area < ABIERTO_M2[0]:  # el mostrador donde está el fregadero
            grandes = [(junto(suya, z), k) for k, z in enumerate(zonas) if z.area >= ABIERTO_M2[0]]
            if not grandes or max(grandes)[0] < 0.5:
                continue
            suya = zonas[max(grandes)[1]]
        if suya.area > ABIERTO_M2[1]:
            continue
        faltan, partes = [z for z in zonas if z.area < ABIERTO_M2[0] and not any(g.intersection(z).area > 0.3 * z.area for g in gradas)], [suya]
        while otras := [z for z in faltan if junto(z, shapely.union_all(partes)) > 0.3 * z.length]:
            partes += otras
            faltan = [z for z in faltan if z not in otras]
        forma = max(_partes(_cerrar(shapely.union_all(partes), 0.02)), key=lambda g: g.area)
        salida.append(Polygon(forma.exterior).difference(lleno))
    return [max(_partes(z), key=lambda g: g.area).simplify(0.02) for z in salida if not z.is_empty]


def leer_planta(doc: Drawing, metros_por_unidad: float, caja: tuple[float, float, float, float],
                m: Mapeo | None = None) -> Vista:
    """`caja` delimita el dibujo en unidades del archivo; los resultados van en metros desde su esquina inferior."""
    m = m or cargar()
    seg, arcos, rotulos, muebles, contornos = _leer(doc, metros_por_unidad, caja, m)
    muros, por_capa = _muros(seg, [Point(q.x, q.y) for q in muebles if q.zona is not None], [q for a in arcos for q in (a.centro, *a.puntas)]) if seg.puntos else (MultiPolygon(), False)
    puertas = _puertas(arcos, muros)
    _ajustar(puertas, muros)
    ventanas = _ventanas(seg, muros, puertas) if seg.puntos else []
    vanos = _vanos(muros, puertas + ventanas)

    def nombres(cara: Polygon) -> list[Rotulo]:
        return [r for r in rotulos if cara.contains(Point(r.x, r.y))]

    firmes = [_tapa(o, muros) for o in (*(_hasta_el_muro(p, muros) for p in puertas), *ventanas)]
    celdas = _caras(muros, firmes + [_tapa(v, muros) for v in vanos])
    utiles = _que_separan(vanos, muros, celdas, nombres, por_capa, _de_vestibulos(vanos, puertas, celdas, nombres, muebles))
    caras = _caras(muros, firmes + [_tapa(v, muros) for v in utiles])

    recintos = []
    base = 0.95 if por_capa else 0.8
    for cara in caras:
        propios = nombres(cara)
        tipos = list(dict.fromkeys(r.tipo for r in propios))
        forma = cara.simplify(0.02)
        recintos.append(RecintoVisto(forma, tipos, len(tipos) == 1 and tipos[0] in m.exteriores,
                                     base if len(tipos) == 1 else 0.5, "muros por capa" if por_capa else "muros por geometría",
                                     sorted({r.handle for r in propios})))
    for forma in _abiertos(seg, muros, caras, muebles):
        propios = nombres(forma)
        tipos = list(dict.fromkeys(r.tipo for r in propios))
        recintos.append(RecintoVisto(Polygon(forma.exterior), tipos, False, 0.5, "borde de la planta", sorted({r.handle for r in propios})))
        caras.append(forma)
    ocupado = shapely.union_all([muros, *caras])
    sueltos = [r for r in rotulos if not any(c.contains(Point(r.x, r.y)) for c in caras)]
    sin_contorno = []
    for r in sueltos:
        # El contorno más pequeño que tiene ese único nombre y colinda con la casa.
        opciones = [(p.area, k, p, h) for k, (p, h) in enumerate(contornos) if p.contains(Point(r.x, r.y))
                    and sum(p.contains(Point(o.x, o.y)) for o in sueltos) == 1 and p.area > 1.5
                    and p.distance(ocupado) < 0.5]
        if opciones and caras:
            _, _, p, h = min(opciones, key=lambda t: t[:2])
            resto = max(_partes(p.difference(ocupado)), key=lambda q: q.area, default=None)
            if resto is not None and resto.area > 0.6 * p.area:
                recintos.append(RecintoVisto(Polygon(resto.exterior).simplify(0.02), [r.tipo], True, 0.6,
                                             "contorno cerrado", sorted({r.handle, h})))
                continue
        sin_contorno.append(r)
    if caras:  # los nombres de una tabla o del título quedan lejos de la casa
        cerca = shapely.union_all(caras).buffer(3)
        escritos = Counter(t for r in recintos for t in r.tipos)
        sin_contorno = [r for r in sin_contorno if cerca.contains(Point(r.x, r.y)) and not escritos[r.tipo]]
    # Una abertura cuenta si da a algún recinto.
    formas = [r.poligono for r in recintos]
    aberturas = [o for o in (*puertas, *ventanas, *utiles)
                 if any(f.distance(LineString([o.a, o.b])) < ESPESOR[1] for f in formas)]
    return Vista(recintos, aberturas, muebles, sin_contorno, por_capa, seg.puntos)


def recintos_de(a, b, formas: list[tuple[str, Polygon]]) -> list[str]:
    """Los recintos (máximo 2) que comunica una abertura, el más cercano de cada lado."""
    linea = LineString([a, b])
    medio, u = np.mean([a, b], 0), (np.array(b) - a) / (math.dist(a, b) or 1)
    n = np.array([-u[1], u[0]])
    ids = []
    for lado in (n, -n):
        # Desde un poco más allá: una puerta dibujada sobre la cara del muro toca su cuarto por los dos lados.
        rayo = LineString([medio + lado * 0.03, medio + lado * (ESPESOR[1] + 0.05)])
        cerca = [(f.distance(Point(medio)), i) for i, f in formas if f.intersects(rayo) and f.distance(linea) < ESPESOR[1]]
        if cerca and (i := min(cerca)[1]) not in ids:
            ids.append(i)
    return ids

