"""Los apartamentos de un edificio: a cuál pertenece cada cuarto y cómo se nombran sus tableros y circuitos.

Una casa no usa nada de esto: sus cuartos no tienen unidad y sus tableros son T1, T2…, que a la vista son TA, TB…
En un edificio el apartamento A tiene el tablero TA y los circuitos CA1, CA2… Las áreas comunes usan la unidad SC, de
servicios comunes. PM es el panel de medidores, de donde salen todos.
"""
import re

import shapely
from shapely import Polygon

COMUN = "SC"
PANEL = "PM"
MAXIMO = 20  # apartamentos: más que eso ya no es un edificio pequeño con servicio monofásico
CONECTORES = ("pasillo", "gradas", "cochera", "cuarto-maquinas", "bodega", "otro", None)  # por donde se llega a varios apartamentos
JUNTOS = 0.02  # m: dos cuartos que comparten borde son un mismo espacio


def _unidad(id_: str, letra: str) -> str | None:
    m = re.fullmatch(rf"{letra}(SC|[A-Z])(\d*)", id_)
    return m and m[1]


def de_tablero(id_: str) -> str | None:
    return None if id_ == PANEL else _unidad(id_, "T")


def de_circuito(id_: str) -> str | None:
    return _unidad(id_, "C")


def rotulo(id_: str) -> str:
    """Cómo se escribe un tablero a la vista: TA y TB los de una casa, que por dentro son T1 y T2. Lo demás queda igual.

    El id no cambia: con él están guardadas las revisiones, y TA es el del apartamento A en un edificio."""
    m = re.fullmatch(r"T([1-9]\d*)", id_)
    return f"T{chr(64 + int(m[1]))}" if m and int(m[1]) <= 26 else id_


def nombre(u: str) -> str:
    return "Áreas comunes" if u == COMUN else f"Apartamento {u}"


def apartamentos(recintos) -> list[str]:
    """Las letras en uso. Vacío en una casa."""
    return sorted({r.unidad.valor for r in recintos} - {None, COMUN})


# --- Reconocerlos ---

def _grupos(nodos: set[str], vecinos: dict[str, set[str]]) -> list[set[str]]:
    quedan, grupos = set(nodos), []
    while quedan:
        grupo, por_ver = set(), [min(quedan)]
        while por_ver:
            if (i := por_ver.pop()) in quedan:
                quedan.remove(i)
                grupo.add(i)
                por_ver += vecinos[i] & quedan
        grupos.append(grupo)
    return grupos


def detectar(niveles, recintos, aberturas) -> dict[str, str]:
    """La unidad de cada recinto, o nada si es una sola vivienda.

    Un apartamento es un grupo de cuartos comunicados por dentro que tiene su cocina, su baño y donde estar. Lo que
    comunica a varios es común.
    """
    por_id, vecinos = {r.id: r for r in recintos}, {r.id: set() for r in recintos}
    formas = {r.id: Polygon(r.poligono) for r in recintos}

    def unir(a: str, b: str) -> None:
        vecinos[a].add(b), vecinos[b].add(a)
    for a in aberturas:
        if a.tipo != "ventana" and len(a.recintos) == 2 and set(a.recintos) <= por_id.keys():
            unir(*a.recintos)
    piso, lista = {n.id: i for i, n in enumerate(niveles)}, list(recintos)
    for i, a in enumerate(lista):
        for b in lista[i + 1:]:
            gradas = a.tipo.valor == b.tipo.valor == "gradas" and abs(piso[a.nivel_id] - piso[b.nivel_id]) == 1 and formas[a.id].intersection(formas[b.id]).area > 1
            if gradas or a.nivel_id == b.nivel_id and formas[a.id].distance(formas[b.id]) < JUNTOS and formas[a.id].buffer(JUNTOS).intersection(formas[b.id]).area > JUNTOS * 0.6:
                unir(a.id, b.id)
    adentro = {r.id for r in recintos if not r.exterior.valor}

    def tipos(g: set[str]) -> set:
        return {por_id[i].tipo.valor for i in g}

    def vivienda(g: set[str]) -> bool:
        t = tipos(g)
        return "bano" in t and "cocina" in t and bool(t & {"dormitorio", "sala", "sala-comedor", "sala-tv"})
    comunes: set[str] = set()

    def partir(g: set[str]) -> list[set[str]]:
        if sum(por_id[i].tipo.valor == "cocina" for i in g) < 2 or sum(por_id[i].tipo.valor == "bano" for i in g) < 2:
            return [g]
        mejor = None
        for i in sorted(i for i in g if por_id[i].tipo.valor in CONECTORES):
            partes = _grupos(g - {i}, vecinos)
            # Si al quitarlo queda un dormitorio suelto, es el pasillo de una casa.
            if sum(map(vivienda, partes)) >= 2 and not any("dormitorio" in tipos(x) and not vivienda(x) for x in partes) and (mejor is None or len(partes) > len(mejor[1])):
                mejor = i, partes
        if mejor is None:
            return [g]
        comunes.add(mejor[0])
        return [y for x in mejor[1] for y in partir(x)]
    grupos = [y for x in _grupos(adentro, vecinos) for y in partir(x)]
    viviendas = [g for g in grupos if vivienda(g)]
    if not 2 <= len(viviendas) <= MAXIMO:
        return {}

    def orden(g: set[str]) -> tuple:
        abajo = min(piso[por_id[i].nivel_id] for i in g)
        x0, y0, *_ = shapely.union_all([formas[i] for i in g if piso[por_id[i].nivel_id] == abajo]).bounds
        return abajo, round(y0), round(x0, 1)
    unidad = {i: "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[k] for k, g in enumerate(sorted(viviendas, key=orden)) for i in g}
    unidad |= dict.fromkeys(comunes, COMUN)
    # Un patio o una bodega a los que solo entra un apartamento son suyos; lo demás es de todos.
    for g in _grupos(por_id.keys() - unidad.keys(), vecinos):
        de = {unidad[v] for i in g for v in vecinos[i] if v in unidad}
        unidad |= dict.fromkeys(g, de.pop() if len(de) == 1 else COMUN)
    return unidad


def raiz(id_: str) -> str:
    """El tablero del que cuelga uno agregado en otra planta: T2 de T1, TA2 de TA."""
    u = de_tablero(id_)
    return f"T{u}" if u else "T1"


def otro_id(u: str | None, usados) -> str:
    return next(i for k in range(2, 100) if (i := f"T{u or ''}{k}") not in usados)


def afuera(id_: str, u: str) -> str:
    """El id en el edificio de un tablero o un circuito que en su apartamento es T1 o C3."""
    letra, n = id_[0], id_[1:]
    return f"{letra}{u}" if letra == "T" and n == "1" else f"{letra}{u}{n}"


def adentro(id_: str, u: str) -> str:
    letra, n = id_[0], id_[1 + len(u):]
    return f"{letra}{n or 1}"


def de_equipo(e, unidad_de: dict[str, str | None]) -> str | None:
    """A quién sirve un equipo. None: uno en cada apartamento."""
    return unidad_de.get(e.recinto_id) or (COMUN if e.tipo in ("porton", "bomba-agua") else None)
