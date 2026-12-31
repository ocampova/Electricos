"""Otra copia de una planta, para que las luces y los tomacorrientes no queden encimados."""
from collections.abc import Iterable, Iterator

import ezdxf
from ezdxf import bbox
from ezdxf.document import Drawing
from ezdxf.entities import DXFEntity, Insert

Caja = tuple[float, float, float, float]
GRANDE = 1.6  # veces la planta: más que eso es el marco de una hoja o una línea de otra cosa


def _piezas(entidades: Iterable[DXFEntity], zona: Caja, cache: bbox.Cache, padre: Insert | None = None) -> Iterator[tuple[DXFEntity, Insert | None]]:
    """Lo que es de la planta. Un bloque que trae varios dibujos se abre."""
    x0, y0, x1, y1 = zona
    limite = GRANDE * max(x1 - x0, y1 - y0)
    for e in entidades:
        b = bbox.extents([e], fast=True, cache=cache)
        if not b.has_data or b.extmin.x > x1 or b.extmax.x < x0 or b.extmin.y > y1 or b.extmax.y < y0:
            continue
        if max(b.size.x, b.size.y) > limite:
            if isinstance(e, Insert):
                yield from _piezas([*e.virtual_entities(), *e.attribs], zona, cache, e)
        elif x0 <= b.center.x <= x1 and y0 <= b.center.y <= y1:
            yield e, padre


def piezas_de(originales: list[DXFEntity], zona: Caja) -> tuple[list[tuple[DXFEntity, Insert | None]], Caja]:
    """Lo que hay que copiar de la zona y lo que ocupa: las cotas y los ejes suelen salirse."""
    cache = bbox.Cache()
    piezas = list(_piezas(originales, zona, cache))
    b = bbox.extents([e for e, _ in piezas], fast=True, cache=cache)
    if not b.has_data:
        return piezas, zona
    return piezas, (min(zona[0], b.extmin.x), min(zona[1], b.extmin.y), max(zona[2], b.extmax.x), max(zona[3], b.extmax.y))


def copiar(doc: Drawing, piezas: list[tuple[DXFEntity, Insert | None]], dx: float) -> None:
    """Las repite a la derecha. Las piezas de otros programas que no se pueden copiar quedan solo en la original."""
    msp = doc.modelspace()
    for e, padre in piezas:
        try:
            otra = e.copy()
            otra.translate(dx, 0, 0)
        except (ezdxf.DXFError, NotImplementedError, AttributeError):
            continue
        if padre is not None:  # dentro de un bloque, la capa 0 y el color 0 son los del bloque
            if otra.dxf.layer == "0":
                otra.dxf.layer = padre.dxf.layer
            if otra.dxf.get("color", 256) == 0:
                otra.dxf.color = padre.dxf.color
        msp.add_entity(otra)
