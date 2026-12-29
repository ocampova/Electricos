"""Paredes de un recinto como una línea continua, cortada por puertas y pasos."""
import math
from dataclasses import dataclass

import shapely
from shapely import LinearRing, Point, Polygon

from electricos.calc.base import MURO
from electricos.modelo import Abertura, Punto, Recinto

CERCA = 0.35  # m: una abertura toca un recinto si está a menos de un muro de distancia
ESQUINA = 0.15  # m: un dispositivo no va pegado a la esquina


@dataclass
class Hueco:
    desde: float  # posición sobre el contorno
    hasta: float
    abertura: Abertura


class Pared:
    """El contorno por dentro de un recinto o, con `por_fuera`, la fachada."""

    def __init__(self, poligono: Polygon, aberturas: list[Abertura], por_fuera: bool = False):
        # Con el cuarto a la izquierda, la normal hacia el espacio útil es la dirección girada 90 grados.
        p = shapely.geometry.polygon.orient(poligono, -1 if por_fuera else 1)
        self.anillo = LinearRing(p.exterior.coords)
        c = list(self.anillo.coords)
        self.lados: list[tuple[float, float, Punto, Punto]] = []  # desde, largo, inicio, dirección
        s = 0.0
        for a, b in zip(c, c[1:]):
            if (largo := math.dist(a, b)) > 1e-6:
                self.lados.append((s, largo, a, ((b[0] - a[0]) / largo, (b[1] - a[1]) / largo)))
                s += largo
        self.largo = s
        self.huecos: list[Hueco] = []
        for x in aberturas:
            if h := self._hueco(x):
                self.huecos.append(h)

    def _hueco(self, x: Abertura) -> Hueco | None:
        ancho, mejor = math.dist(*x.extremos), None
        for s, largo, (ax, ay), (ux, uy) in self.lados:
            t = [(px - ax) * ux + (py - ay) * uy for px, py in x.extremos]
            atras = [(px - ax) * uy - (py - ay) * ux for px, py in x.extremos]  # hacia el muro
            traslape = min(max(t), largo) - max(min(t), 0)
            lejos = max(map(abs, atras))
            if traslape >= 0.7 * ancho and min(atras) > -0.12 and lejos < CERCA and (mejor is None or lejos < mejor[0]):
                mejor = lejos, Hueco(s + max(min(t), 0), s + min(max(t), largo), x)
        return mejor and mejor[1]

    def punto(self, s: float) -> tuple[Punto, float]:
        """El punto y el giro de un símbolo pegado a la pared ahí."""
        s %= self.largo
        desde, _, (ax, ay), (ux, uy) = next((x for x in reversed(self.lados) if x[0] <= s), self.lados[0])
        t = s - desde
        return (round(ax + ux * t, 3), round(ay + uy * t, 3)), round(math.degrees(math.atan2(uy, ux)), 1) % 360

    def lugar(self, q: Punto) -> float:
        return self.anillo.project(Point(q))

    def lejos_de_esquinas(self, s: float) -> float:
        s %= self.largo
        desde, largo, *_ = next((x for x in reversed(self.lados) if x[0] <= s), self.lados[0])
        return desde + largo / 2 if largo <= 2 * ESQUINA else min(max(s, desde + ESQUINA), desde + largo - ESQUINA)

    def libre(self, s: float, margen: float = 0.05) -> bool:
        s %= self.largo
        return not any(h.desde - margen < s < h.hasta + margen for h in self.huecos if h.abertura.tipo != "ventana")

    def tramos(self, ventanas: bool = False, tambien: list[tuple[float, float]] = ()) -> list[tuple[float, float]]:
        """Tramos continuos de pared. El último puede pasar del final del contorno y seguir desde el principio."""
        cortes = sorted([(h.desde, h.hasta) for h in self.huecos if ventanas or h.abertura.tipo != "ventana"] + list(tambien))
        if not cortes:
            return [(0.0, self.largo)]
        unidos = [list(cortes[0])]
        for a, b in cortes[1:]:
            if a <= unidos[-1][1]:
                unidos[-1][1] = max(unidos[-1][1], b)
            else:
                unidos.append([a, b])
        fin = [*unidos[1:], [unidos[0][0] + self.largo, 0]]
        return [(a[1], b[0]) for a, b in zip(unidos, fin) if b[0] - a[1] > 0.01]

    def repartir(self, tramo: tuple[float, float], alcance: float) -> list[float]:
        """Posiciones para que ningún punto del tramo quede a más de `alcance`."""
        a, b = tramo
        n = max(1, math.ceil((b - a) / (2 * alcance) - 1e-9))
        while True:
            lugares = [self._cerca(a + (i + 0.5) * (b - a) / n) for i in range(n)]
            if hueco_maximo(lugares, tramo) <= alcance + 1e-6 or n > 200:
                return lugares
            n += 1

    def _cerca(self, s: float) -> float:
        """Aleja de la esquina sin perder la vuelta en un tramo que pasa por el inicio."""
        return s - s % self.largo + self.lejos_de_esquinas(s)


def hueco_maximo(lugares: list[float], tramo: tuple[float, float]) -> float:
    """La mayor distancia entre un punto del tramo y su tomacorriente más cercano."""
    a, b = tramo
    dentro = sorted(s for s in lugares if a - 0.01 <= s <= b + 0.01)
    if not dentro:
        return math.inf
    return max(dentro[0] - a, b - dentro[-1], *((y - x) / 2 for x, y in zip(dentro, dentro[1:])))


def fachada(recintos: list[Recinto], aberturas: list[Abertura]) -> Pared | None:
    """La cara exterior de la casa en una planta."""
    if not recintos:
        return None
    forma = shapely.union_all([Polygon(r.poligono) for r in recintos]).buffer(2 * MURO, join_style="mitre").buffer(-MURO, join_style="mitre")
    mayor = max(shapely.get_parts(forma), key=lambda g: g.area)
    return Pared(Polygon(mayor.exterior).simplify(0.02), aberturas, por_fuera=True)


def recinto_de(q: Punto, recintos: list[Recinto]) -> Recinto | None:
    """El recinto de un punto que puede estar pegado a la pared. Los de afuera ceden ante los de adentro."""
    p, mejor = Point(q), None
    for r in recintos:
        fuera = bool(r.exterior.valor)
        d = Polygon(r.poligono).distance(p)
        if d <= (0.25 if fuera else 0.03) and (mejor is None or (fuera, d) < mejor[0]):
            mejor = (fuera, d), r
    return mejor and mejor[1]
