"""Medidas geométricas del diagnóstico: arcos de puerta, grupos de entidades y bloques explotados."""
import math
from collections import Counter, defaultdict
from collections.abc import Iterable
from statistics import median

import numpy as np
import shapely
from ezdxf import bbox
from ezdxf.document import Drawing
from ezdxf.entities import DXFEntity, Insert

METROS_POR_UNIDAD = {"mm": 0.001, "cm": 0.01, "m": 1.0, "in": 0.0254, "ft": 0.3048}
SEPARACION_PLANTAS_M = 2.0
PROPORCION_PLANTA = 0.05
ANCHO_PUERTA_M = (0.55, 1.25)  # radio del abatimiento; los rangos por unidad no se traslapan
PUERTA_COMUN_M = (0.7, 1.05)
AMPLIACIONES = (2, 2.5, 4, 5)  # la lámina a 1:50 dibujada como si fuera a 1:100, y parecidas

Caja = tuple[float, float, float, float]


def es_abatimiento(e: DXFEntity) -> bool:
    if e.dxftype() != "ARC":
        return False
    return abs((e.dxf.end_angle - e.dxf.start_angle) % 360 - 90) < 2


def radios_de_puerta(doc: Drawing) -> list[float]:
    """Radios de los arcos de 90° del modelo, sueltos o dentro de bloques a cualquier profundidad."""
    cache: dict[str, list[float]] = {}

    def de_bloque(nombre: str, en_curso: frozenset[str]) -> list[float]:
        if nombre in cache:
            return cache[nombre]
        if nombre in en_curso or nombre not in doc.blocks:
            return []
        cache[nombre] = _radios(doc.blocks[nombre], en_curso | {nombre})
        return cache[nombre]

    def _radios(entidades: Iterable[DXFEntity], en_curso: frozenset[str]) -> list[float]:
        radios = []
        for e in entidades:
            if es_abatimiento(e):
                radios.append(e.dxf.radius)
            elif isinstance(e, Insert):
                sx, sy = abs(e.dxf.xscale), abs(e.dxf.yscale)
                if math.isclose(sx, sy, rel_tol=0.01):
                    radios += [r * sx for r in de_bloque(e.dxf.name, en_curso) for _ in range(max(1, e.mcount))]
        return radios

    return _radios(doc.modelspace(), frozenset())


def puertas_ampliadas(doc: Drawing) -> tuple[str, float, int, float] | None:
    """Una casa insertada a otro tamaño (al doble, para que la lámina quede a cierta escala): (unidad, ampliación, puertas, proporción)."""
    grupos: dict[float, list[float]] = defaultdict(list)

    def ver(entidades: Iterable[DXFEntity], ampliacion: float, nivel: int) -> None:
        for e in entidades:
            if es_abatimiento(e):
                grupos[round(ampliacion, 3)].append(e.dxf.radius)
            elif isinstance(e, Insert) and nivel < 6 and e.dxf.name in doc.blocks and math.isclose(abs(e.dxf.xscale), abs(e.dxf.yscale), rel_tol=0.01):
                bloque = doc.blocks[e.dxf.name]
                if 1 <= len(hojas := [x.dxf.radius for x in bloque if es_abatimiento(x)]) <= 2:  # la puerta misma: su escala le da el ancho
                    grupos[round(ampliacion, 3)].extend(r * abs(e.dxf.xscale) for r in hojas)
                else:
                    ver(bloque, ampliacion * abs(e.dxf.xscale), nivel + 1)
    ver(doc.modelspace(), 1.0, 0)
    mejor = None
    for k, radios in grupos.items():
        unidad, n, proporcion = unidad_por_puertas([r for r in radios if r > max(radios) / 5])  # los arcos chicos son de muebles y símbolos
        if unidad and k not in (0.0, 1.0) and n >= 4 and proporcion >= 0.7 and (mejor is None or n > mejor[2]):
            mejor = unidad, k, n, proporcion
    return mejor


def veces_ampliada(radios: list[float], declarada: str, estimada: str) -> float | None:
    """Cuántas veces su tamaño está dibujada la casa, si eso explica mejor las puertas que un error en la unidad del archivo."""
    r = median([r for r in radios if r > max(radios) / 5])
    if PUERTA_COMUN_M[0] <= r * METROS_POR_UNIDAD[estimada] <= PUERTA_COMUN_M[1]:
        return None
    return next((k for k in AMPLIACIONES if PUERTA_COMUN_M[0] <= r * METROS_POR_UNIDAD[declarada] / k <= PUERTA_COMUN_M[1]), None)


def unidad_por_puertas(radios: list[float]) -> tuple[str | None, int, float]:
    """Unidad en la que los arcos miden como puertas reales: (unidad, arcos a favor, proporción)."""
    votos = Counter(u for r in radios for u, f in METROS_POR_UNIDAD.items()
                    if ANCHO_PUERTA_M[0] <= r * f <= ANCHO_PUERTA_M[1])
    if not votos:
        return None, 0, 0.0
    (unidad, n), = votos.most_common(1)
    return unidad, n, n / votos.total()


def cajas(entidades: Iterable[DXFEntity]) -> list[tuple[DXFEntity, Caja]]:
    cache = bbox.Cache()
    salida = []
    for e in entidades:
        try:
            c = bbox.extents([e], fast=True, cache=cache)
        except Exception:  # una entidad dañada no detiene el diagnóstico
            continue
        if c.has_data and all(math.isfinite(v) for v in (*c.extmin, *c.extmax)):
            salida.append((e, (c.extmin.x, c.extmin.y, c.extmax.x, c.extmax.y)))
    return salida


def union(cs: Iterable[Caja]) -> Caja:
    xs0, ys0, xs1, ys1 = zip(*cs, strict=True)
    return min(xs0), min(ys0), max(xs1), max(ys1)


def agrupar(cs: list[Caja], separacion: float) -> list[list[int]]:
    """Une las cajas que están a menos de `separacion` y devuelve los índices de cada grupo.

    Une las áreas en lugar de comparar pares: en un dibujo denso los pares no caben en memoria.
    """
    if not cs:
        return []
    m = separacion / 2
    x0, y0, x1, y1 = np.array(cs).T
    areas = shapely.box(x0 - m, y0 - m, x1 + m, y1 + m)
    partes = shapely.get_parts(shapely.union_all(areas))
    centros = shapely.points((x0 + x1) / 2, (y0 + y1) / 2)
    grupos = defaultdict(list)
    for caja, parte in zip(*shapely.STRtree(partes).query(centros, predicate="intersects"), strict=True):
        grupos[int(parte)].append(int(caja))
    return list(grupos.values())


def dibujos_separados(cs: list[Caja], metro: float) -> list[tuple[Caja, int]]:
    """Los dibujos del modelo, del más denso al menos denso: (extensión, entidades). `metro`: unidades por metro."""
    grupos = sorted(agrupar(cs, SEPARACION_PLANTAS_M * metro), key=len, reverse=True)
    return [(union(cs[i] for i in g), len(g)) for g in grupos if len(g) >= PROPORCION_PLANTA * len(cs)]


def _firma(e: DXFEntity) -> tuple | None:
    """Describe la forma sin su posición ni su giro."""
    def r(v: float) -> float:
        return float(f"{v:.3g}")

    match e.dxftype():
        case "LINE":
            return "LINE", r(e.dxf.start.distance(e.dxf.end))
        case "CIRCLE":
            return "CIRCLE", r(e.dxf.radius)
        case "ARC":
            return "ARC", r(e.dxf.radius), r((e.dxf.end_angle - e.dxf.start_angle) % 360)
        case "ELLIPSE":
            return "ELLIPSE", r(e.dxf.major_axis.magnitude), r(e.dxf.ratio)
        case "LWPOLYLINE":
            p = [(x, y) for x, y, *_ in e.get_points()]
            pares = list(zip(p, p[1:] + (p[:1] if e.closed else []), strict=False))
            return "LWPOLYLINE", *sorted(r(math.dist(a, b)) for a, b in pares)
    return None


def cajas_de_puertas(doc: Drawing, con_caja: list[tuple[DXFEntity, Caja]]) -> list[Caja]:
    """Dónde están las puertas: arcos sueltos y bloques que contienen uno directamente."""
    bloques = {b.name.lower() for b in doc.blocks if any(es_abatimiento(e) for e in b)}
    return [c for e, c in con_caja
            if es_abatimiento(e) or (isinstance(e, Insert) and e.dxf.name.lower() in bloques)]


def grupos_repetidos(con_caja: list[tuple[DXFEntity, Caja]], tamano_max: float) -> list[tuple[int, list[Caja]]]:
    """Formas sueltas repetidas: (entidades por grupo, dónde está cada repetición).

    Un bloque explotado deja la misma forma repetida. Es un indicio, no una certeza.
    """
    piezas = [(f, c) for e, c in con_caja
              if max(c[2] - c[0], c[3] - c[1]) <= tamano_max and (f := _firma(e)) is not None]
    formas: dict[tuple, list[Caja]] = defaultdict(list)
    for grupo in agrupar([c for _, c in piezas], tamano_max / 1000):
        firmas = tuple(sorted(piezas[i][0] for i in grupo))
        x0, y0, x1, y1 = union(piezas[i][1] for i in grupo)
        reconocible = len(firmas) >= 3 or (len(firmas) == 2 and any(f[0] == "ARC" for f in firmas))
        if reconocible and len(firmas) <= 60 and max(x1 - x0, y1 - y0) <= tamano_max:
            formas[firmas].append((x0, y0, x1, y1))
    return [(len(firmas), lugares) for firmas, lugares in formas.items() if len(lugares) >= 2]
