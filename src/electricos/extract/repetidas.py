"""Un archivo suele traer la misma casa varias veces: amueblada, acotada, modulada. Se diseña una sola."""
from dataclasses import dataclass, field

import shapely
from shapely import Point, Polygon
from shapely.affinity import translate

from electricos.modelo import Punto

IGUAL = 0.9  # parte de los cuartos que coincide al poner una sobre otra; los muros modulados mueven algo los bordes
PARECIDA = 0.6  # dos plantas distintas de una casa quedan muy por debajo
APARTE_M = 3.0  # más cerca que eso son vecinas en el terreno, no otra copia del dibujo
MIN_CUARTOS = 3
CHICO_M2 = 3.0  # lo que mide un vestíbulo


@dataclass
class Casa:
    nivel: str
    cuartos: list[Polygon]
    recintos: set[str]
    completa: int  # cuánto se le reconoció
    gradas: bool
    titulo: str | None = None
    zona: Polygon = field(init=False)

    def __post_init__(self):
        self.zona = shapely.union_all(self.cuartos)


def _coincide(a: list[Polygon], b: list[Polygon]) -> float:
    """Qué parte de `a` tiene un cuarto igual en `b`.

    Una copia sin puertas no deja ver que un vestíbulo es parte de la sala: se compara el cuarto con lo chico que el otro ya trae unido.
    """
    def con_lo_chico(x: Polygon, lista: list[Polygon], entero: Polygon) -> Polygon:
        chicos = [z for z in lista if z is not x and z.area <= CHICO_M2 and entero.intersection(z).area > 0.9 * z.area]
        return shapely.union_all([x, *chicos]) if chicos else x

    def mejor(x: Polygon) -> float:
        salida = 0
        for y in b:
            if (c := x.intersection(y).area) <= 0.1 * min(x.area, y.area):
                continue
            if x.area <= CHICO_M2 and c > 0.9 * x.area and x.area < y.area / 2:  # cuenta lo que cuente el cuarto que lo contiene
                x_ = max((z for z in a if z is not x), key=lambda z: z.intersection(y).area, default=x)
                u, v = con_lo_chico(x_, a, y), y
            else:
                u, v = con_lo_chico(x, a, y), con_lo_chico(y, b, x)
            comun = u.intersection(v).area
            salida = max(salida, comun / (u.area + v.area - comun))
        return salida
    return sum(mejor(x) * x.area for x in a) / sum(x.area for x in a)


def semejanza(a: Casa, b: Casa) -> float:
    """De 0 a 1. Las pone una sobre otra por sus cuartos grandes: los bordes cambian si falta uno.

    A la copia menos completa le puede faltar un cuarto abierto, como la cochera, que solo se reconoce por su nombre.
    """
    if a.completa > b.completa:
        a, b = b, a
    if not 0.5 < a.zona.area / b.zona.area < 1.2:
        return 0.0
    mejor = 0.0
    for x in sorted(a.cuartos, key=lambda x: -x.area)[:3]:
        for y in b.cuartos:
            if 0.8 < x.area / y.area < 1.25:
                dx, dy = x.centroid.x - y.centroid.x, x.centroid.y - y.centroid.y
                mejor = max(mejor, _coincide(a.cuartos, [translate(z, dx, dy) for z in b.cuartos]))
    return mejor


def casas(niveles, recintos, aberturas, muebles) -> list[Casa]:
    """Los cuartos juntos de cada dibujo. Un detalle suelto no llega a tres."""
    salida = []
    for n in niveles:
        formas = {r.id: Polygon(r.poligono) for r in recintos if r.nivel_id == n.id}
        tipos = {r.id: r.tipo.valor for r in recintos}
        for zona in shapely.get_parts(shapely.union_all([f.buffer(0.5) for f in formas.values()])):
            suyos = {i for i, f in formas.items() if zona.contains(f.representative_point())}
            if len(suyos) < MIN_CUARTOS:
                continue
            dentro = [m.tipo for m in muebles if m.nivel_id == n.id and zona.contains(Point(m.posicion))]
            abiertas = sum(a.nivel_id == n.id and zona.intersects(shapely.LineString(a.extremos)) for a in aberturas)
            salida.append(Casa(n.id, [formas[i] for i in suyos], suyos, 3 * sum(tipos[i] is not None for i in suyos) + len(dentro) + abiertas,
                               "gradas" in dentro or any(tipos[i] == "gradas" for i in suyos)))
    return salida


def _misma(a: Casa, b: Casa) -> bool:
    """Si los títulos dicen plantas distintas, o solo uno dice cuál es, son dos plantas aunque sean iguales."""
    return a.titulo == b.titulo and (a.nivel != b.nivel or a.zona.distance(b.zona) >= APARTE_M)


def escoger(todas: list[Casa]) -> tuple[list[tuple[Casa, Casa]], list[tuple[Casa, Casa]]]:
    """(copia, la que queda) de cada casa repetida, y (una, otra) de las que solo se parecen."""
    grupos: list[list[Casa]] = []
    for c in todas:
        g = next((g for g in grupos if all(_misma(c, x) for x in g) and any(semejanza(c, x) >= IGUAL for x in g)), None)
        if g is None:
            grupos.append([c])
        else:
            g.append(c)
    dudosas = []
    if len(grupos) == 1 and len(grupos[0]) > 1 and grupos[0][0].gradas and grupos[0][0].titulo is None:
        # Hay gradas, pero no otra planta distinta ni un título: puede ser la de arriba.
        dudosas, grupos = [(c, grupos[0][0]) for c in grupos[0][1:]], [[c] for c in grupos[0]]

    def dibujo(nivel: str) -> tuple:
        suyas = [max((c.completa for c in g if c.nivel == nivel), default=None) for g in grupos]
        return sum(x is not None for x in suyas), sum(x or 0 for x in suyas)
    orden = {n: i for i, n in enumerate(sorted({c.nivel: None for c in todas}, key=dibujo, reverse=True))}
    copias, quedan = [], []
    for g in grupos:  # las plantas de una casa salen del mismo dibujo, si las trae todas
        mejor = min(g, key=lambda c: (orden[c.nivel], -c.completa))
        quedan.append(mejor)
        copias += [(c, mejor) for c in g if c is not mejor]
    if not dudosas:
        for i, a in enumerate(quedan):
            for b in quedan[i + 1:]:
                if _misma(a, b) and semejanza(a, b) >= PARECIDA:
                    dudosas.append((b, a) if b.completa <= a.completa else (a, b))
    return copias, dudosas


class Reparto:
    """De qué casa es cada cosa del dibujo: la más cercana."""

    def __init__(self, todas: list[Casa], fuera: list[Casa]):
        self.todas, self.fuera = todas, {id(c) for c in fuera}

    def sobra(self, nivel: str, q: Punto) -> bool:
        cerca = min((c for c in self.todas if c.nivel == nivel), key=lambda c: c.zona.distance(Point(q)), default=None)
        return cerca is not None and id(cerca) in self.fuera


def medio(a: Punto, b: Punto) -> Punto:
    return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
