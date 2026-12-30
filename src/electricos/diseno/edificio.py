"""Un edificio de apartamentos: cada apartamento se resuelve como una vivienda aparte y aquí se juntan."""
import math
from types import SimpleNamespace

import numpy as np
import shapely
from shapely import Polygon

from electricos import unidades
from electricos.diseno.catalogo import catalogo
from electricos.diseno.paredes import Pared
from electricos.modelo import Abertura, Dato, Dispositivo, Positivo, Recinto, Tablero

IGUAL_M = 0.12  # m: dos apartamentos dibujados con el mismo plano no difieren más


def es_edificio(p) -> bool:
    return bool(unidades.apartamentos(p.recintos))


def es_apartamento(p) -> bool:
    return p.requisitos.tipo_vivienda == "apartamento" or es_edificio(p)


def unidad_de(p) -> dict[str, str | None]:
    return {r.id: r.unidad.valor for r in p.recintos}


def de_dispositivo(p) -> dict[str, str | None]:
    """El apartamento al que pertenece cada dispositivo: el de su circuito y, si no tiene, el de su cuarto."""
    cuartos, por_id, salida = unidad_de(p), {d.id: d for d in p.dispositivos}, {}
    for d in p.dispositivos:
        luz = next((por_id[i] for i in d.controla if i in por_id and por_id[i].circuito_id), None)
        c = d.circuito_id or luz and luz.circuito_id
        salida[d.id] = None if d.tipo == "medidor" else c and unidades.de_circuito(c) or cuartos.get(d.recinto_id) or unidades.COMUN
    return salida


def recortar(p, u: str, solo_sus_plantas: bool = False) -> SimpleNamespace:
    """Una unidad como si fuera un proyecto. Sus tableros y circuitos se llaman T1, C1… mientras se trabaja con ella.

    `ajenas` son las aberturas que dan a otra unidad y `vecinos`, las formas de los demás cuartos por planta."""
    recintos = [r for r in p.recintos if r.unidad.valor == u]
    ids, cuartos = {r.id for r in recintos}, unidad_de(p)
    de = de_dispositivo(p)
    circuitos = [c.model_copy(update={"id": unidades.adentro(c.id, u), "tablero_id": unidades.adentro(c.tablero_id, u)}) for c in p.circuitos if unidades.de_circuito(c.id) == u]
    tableros = [t.model_copy(update={"id": unidades.adentro(t.id, u), "alimentado_por": None if t.alimentado_por == unidades.PANEL else unidades.adentro(t.alimentado_por, u)})
                for t in p.tableros if unidades.de_tablero(t.id) == u]
    equipos = [e for e in p.requisitos.equipos if (x := unidades.de_equipo(e, cuartos)) == u or x is None and u != unidades.COMUN]
    suyos = {n.id for n in p.niveles if any(r.nivel_id == n.id for r in recintos)}
    return SimpleNamespace(**{
        **(vars(p) if isinstance(p, SimpleNamespace) else {k: getattr(p, k) for k in type(p).model_fields}),
        "unidad": u, "recintos": recintos, "circuitos": circuitos, "tableros": tableros,
        "niveles": [n for n in p.niveles if n.id in suyos] if solo_sus_plantas and suyos else p.niveles,
        "aberturas": [a for a in p.aberturas if not a.recintos or ids & set(a.recintos)],
        "ajenas": {a.id for a in p.aberturas if ids & set(a.recintos) and any(cuartos.get(i, u) != u for i in a.recintos)},
        "muebles": [m for m in p.muebles if m.recinto_id in ids],
        "requisitos": p.requisitos.model_copy(update={"tipo_vivienda": "casa" if u == unidades.COMUN else "apartamento", "equipos": equipos}),
        "dispositivos": [d if d.circuito_id is None or unidades.de_circuito(d.circuito_id) != u else d.model_copy(update={"circuito_id": unidades.adentro(d.circuito_id, u)})
                         for d in p.dispositivos if de[d.id] == u]})


def devolver(s: SimpleNamespace) -> tuple[list[Tablero], list, list[Dispositivo]]:
    """Los tableros, circuitos y dispositivos de una unidad con sus nombres en el edificio."""
    u = s.unidad
    tableros = [t.model_copy(update={"id": unidades.afuera(t.id, u), "alimentado_por": unidades.afuera(t.alimentado_por, u) if t.alimentado_por else unidades.PANEL}) for t in s.tableros]
    circuitos = [c.model_copy(update={"id": unidades.afuera(c.id, u), "tablero_id": unidades.afuera(c.tablero_id, u)}) for c in s.circuitos]
    return tableros, circuitos, [d.model_copy(update={"circuito_id": unidades.afuera(d.circuito_id, u)}) if d.circuito_id else d for d in s.dispositivos]


def panel(p) -> Tablero:
    """El panel de medidores está donde la persona puso el medidor."""
    m = next((d for d in p.dispositivos if d.tipo == "medidor"), None)
    return Tablero(id=unidades.PANEL, nivel_id=m.nivel_id if m else p.niveles[0].id, posicion=m and m.posicion, rotacion_grados=m.rotacion_grados if m else 0, alimentado_por=None,
                   longitud_alimentador_m=Dato[Positivo](valor=None, estado="revisar", origen="el punto de entrega lo define la compañía eléctrica"),
                   con_neutro=Dato[bool](valor=True, estado="propuesto", origen="servicio de tres hilos"))


# --- Apartamentos iguales ---

class Copia:
    """El movimiento que lleva un apartamento a donde está otro igual: girarlo, reflejarlo y correrlo."""

    def __init__(self, m: np.ndarray, desde: tuple[float, float], hasta: tuple[float, float], pares: dict[str, Recinto], niveles: dict[str, str]):
        self.m, self.desde, self.hasta, self.pares, self.niveles = m, np.array(desde), np.array(hasta), pares, niveles

    def punto(self, q) -> tuple[float, float]:
        x, y = self.m @ (np.array(q) - self.desde) + self.hasta
        return round(float(x), 3), round(float(y), 3)

    def giro(self, g: float) -> float:
        """Lo de pared mira hacia adentro del cuarto: se gira esa dirección y no la de la pared, que al reflejar se invierte."""
        r = math.radians(g + 90)
        x, y = self.m @ np.array([math.cos(r), math.sin(r)])
        return round(math.degrees(math.atan2(y, x)) - 90, 1) % 360


MOVIMIENTOS = [np.array(m) for m in (((1, 0), (0, 1)), ((-1, 0), (0, 1)), ((1, 0), (0, -1)), ((-1, 0), (0, -1)), ((0, 1), (1, 0)), ((0, -1), (1, 0)), ((0, 1), (-1, 0)), ((0, -1), (-1, 0)))]


def _esquina(recintos: list[Recinto], m: np.ndarray) -> tuple[float, float]:
    q = np.concatenate([np.array(r.poligono) @ m.T for r in recintos])
    return tuple(q.min(axis=0))


def _da_a(p, a: Abertura, u: str) -> tuple:
    """Qué hay al otro lado de una puerta. Dos apartamentos iguales entran por lados parecidos."""
    otros = [r for r in p.recintos if r.id in a.recintos and r.unidad.valor != u]
    return a.tipo, len([i for i in a.recintos]) - len(otros), "comun" if any(r.unidad.valor == unidades.COMUN for r in otros) else "otro" if otros else ""


def copia(p, u: str, v: str) -> Copia | None:
    """Cómo pasar del apartamento `u` al `v`, si son iguales."""
    a, b = ([r for r in p.recintos if r.unidad.valor == x and not r.exterior.valor] for x in (u, v))
    plantas = [[n.id for n in p.niveles if any(r.nivel_id == n.id for r in x)] for x in (a, b)]
    if len(a) != len(b) or len(plantas[0]) != len(plantas[1]) or sorted(str(r.tipo.valor) for r in a) != sorted(str(r.tipo.valor) for r in b):
        return None
    cuartos = unidad_de(p)
    equipos = [sorted((e.tipo, e.carga_w.valor or 0, e.volts.valor or 0) for e in p.requisitos.equipos if unidades.de_equipo(e, cuartos) in (x, None)) for x in (u, v)]
    if equipos[0] != equipos[1]:
        return None
    niveles = dict(zip(*plantas, strict=True))
    formas_b = [(r, Polygon(r.poligono)) for r in b]
    puertas = [[x for x in p.aberturas if {r.id for r in y} & set(x.recintos)] for y in (a, b)]
    if len(puertas[0]) != len(puertas[1]):
        return None
    for m in MOVIMIENTOS:
        c = Copia(m, (0, 0), tuple(np.array(_esquina(b, np.eye(2))) - np.array(_esquina(a, m))), {}, niveles)
        for r in a:
            f = Polygon([c.punto(q) for q in r.poligono])
            par = next((x for x, g in formas_b if x.tipo.valor == r.tipo.valor and x.nivel_id == niveles[r.nivel_id] and x.id not in {y.id for y in c.pares.values()}
                        and f.centroid.distance(g.centroid) < IGUAL_M and shapely.hausdorff_distance(f.exterior, g.exterior) < IGUAL_M), None)
            if par is None:
                break
            c.pares[r.id] = par
        else:
            quedan = [(x.nivel_id, _da_a(p, x, v), np.mean(x.extremos, axis=0)) for x in puertas[1]]
            for x in puertas[0]:
                q = c.punto(np.mean(x.extremos, axis=0))
                i = next((i for i, (n, t, w) in enumerate(quedan) if n == niveles[x.nivel_id] and t == _da_a(p, x, u) and math.dist(q, w) < 2 * IGUAL_M), None)
                if i is None:
                    break
                quedan.pop(i)
            else:
                return c
    return None


def iguales(p) -> list[list[str]]:
    """Los apartamentos agrupados: los de un mismo grupo tienen los mismos cuartos."""
    grupos: list[list[str]] = []
    for u in unidades.apartamentos(p.recintos):
        g = next((g for g in grupos if copia(p, g[0], u)), None)
        if g is None:
            grupos.append([u])
        else:
            g.append(u)
    return grupos


def calcar(p, s: SimpleNamespace, v: str, c: Copia) -> SimpleNamespace:
    """La instalación de la unidad `s`, todavía con sus nombres de adentro, puesta en el apartamento `v`."""
    nueva, n = recortar(p, v), 0
    ids = {}
    for d in s.dispositivos:
        n += 1
        ids[d.id] = f"D{v}{n}"
    paredes = {r.id: Pared(Polygon(r.poligono), []) for r in p.recintos if r.unidad.valor == v}
    muro = {k: t.muro for k, t in catalogo().tipos.items()}

    def pasar(q, giro: float, tipo: str, recinto: str | None) -> dict:
        q, par = c.punto(q), c.pares.get(recinto)
        if muro[tipo]:
            giro = c.giro(giro)
            if par:  # los planos no son idénticos al milímetro
                w = paredes[par.id]
                q = w.punto(w.lugar(q))[0]
        return {"posicion": q, "rotacion_grados": giro, **({"recinto_id": par.id if par else None} if recinto else {})}
    equipos, otros = ([e for e in sorted(x.requisitos.equipos, key=lambda e: (e.tipo, e.carga_w.valor or 0, e.volts.valor or 0))] for x in (s, nueva))
    equipo = {a.id: b.id for a, b in zip(equipos, otros, strict=True)}
    nueva.dispositivos = [d.model_copy(update={"id": ids[d.id], "nivel_id": c.niveles.get(d.nivel_id, d.nivel_id), "controla": [ids[i] for i in d.controla if i in ids],
                                               **pasar(d.posicion, d.rotacion_grados, d.tipo, d.recinto_id)}) for d in s.dispositivos]
    from electricos.diseno.paredes import recinto_de
    nueva.tableros = [t.model_copy(update={"nivel_id": c.niveles.get(t.nivel_id, t.nivel_id), **(
        {k: x for k, x in pasar(t.posicion, t.rotacion_grados, "tablero", getattr(recinto_de(t.posicion, [r for r in s.recintos if r.nivel_id == t.nivel_id]), "id", None)).items() if k != "recinto_id"}
        if t.posicion else {})}) for t in s.tableros]
    nueva.circuitos = [k.model_copy(update={"equipo_id": equipo.get(k.equipo_id)}) for k in s.circuitos]
    return nueva
