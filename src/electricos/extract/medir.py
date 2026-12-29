"""Qué tanto acertó el programa, comparado con lo que marcó una persona."""
from typing import Annotated

from pydantic import Field
from shapely import Polygon

from electricos.modelo import Modelo, Recinto

IOU_MINIMO = 0.8
Cuenta = Annotated[int, Field(ge=0)]


class Acierto(Modelo):
    recintos: Cuenta = Field(description="Los que marcó la persona.")
    con_forma: Cuenta = Field(description="Los que el programa encontró con casi la misma forma.")
    con_tipo: Cuenta = Field(description="De esos, los que además tenían el mismo tipo.")
    de_mas: Cuenta = Field(description="Los que el programa encontró y no existen.")


def medir(encontrados: list[Recinto], correctos: list[Recinto]) -> Acierto:
    """Compara formas del mismo nivel; cada recinto encontrado se usa una sola vez."""
    pares = []
    for i, c in enumerate(correctos):
        fc = Polygon(c.poligono)
        for j, e in enumerate(encontrados):
            fe = Polygon(e.poligono)
            if c.nivel_id == e.nivel_id and fc.intersects(fe):
                iou = fc.intersection(fe).area / fc.union(fe).area
                if iou >= IOU_MINIMO:
                    pares.append((iou, i, j))
    usados_c: dict[int, int] = {}
    for _, i, j in sorted(pares, reverse=True):
        if i not in usados_c and j not in usados_c.values():
            usados_c[i] = j
    return Acierto(recintos=len(correctos), con_forma=len(usados_c), de_mas=len(encontrados) - len(usados_c),
                   con_tipo=sum(correctos[i].tipo.valor == encontrados[j].tipo.valor for i, j in usados_c.items()))
