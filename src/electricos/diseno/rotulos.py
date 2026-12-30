"""Dónde va cada rótulo de la planta para que no tape símbolos, tuberías ni otros rótulos."""
import math
from collections.abc import Iterable

from electricos.modelo import Punto

Caja = tuple[float, float, float, float]
SIMBOLO, ROTULO, TEXTO, TUBO, RAYAS = 8.0, 10.0, 6.0, 1.0, 3.0  # cuánto molesta tapar cada cosa


def ancho(s: str, alto: float) -> float:
    return 0.74 * alto * len(s)


def alrededor(c: Punto, w: float, h: float, r: float) -> list[Punto]:
    """Centros para un rectángulo de w x h pegado a un símbolo de radio r: primero a la derecha, como se acostumbra."""
    x, y = r + w / 2, r + h / 2
    lugares = [(x, -h / 3), (-x, -h / 3), (0, -y), (0, y), (x * 0.85, -y * 0.8), (-x * 0.85, -y * 0.8), (x * 0.85, y * 0.8), (-x * 0.85, y * 0.8)]
    return [(c[0] + k * a, c[1] + k * b) for k in (1, 1.5) for a, b in lugares]


class Ocupado:
    def __init__(self) -> None:
        self.cajas: list[tuple[Caja, float]] = []

    def poner(self, c: Punto, w: float, h: float, peso: float) -> None:
        self.cajas.append(((c[0] - w / 2, c[1] - h / 2, c[0] + w / 2, c[1] + h / 2), peso))

    def por(self, puntos: Iterable[Punto], peso: float = TUBO, lado: float = 0.05) -> None:
        for q in puntos:
            self.poner(q, lado, lado, peso)

    def costo(self, c: Punto, w: float, h: float) -> float:
        x0, y0, x1, y1 = c[0] - w / 2, c[1] - h / 2, c[0] + w / 2, c[1] + h / 2
        return sum(p for (a, b, d, e), p in self.cajas if a < x1 and d > x0 and b < y1 and e > y0)

    def mejor(self, lugares: list[Punto], w: float, h: float) -> Punto:
        """El primero de los que menos tapan, y lo aparta."""
        c = min(lugares, key=lambda q: self.costo(q, w, h))
        self.poner(c, w, h, ROTULO)
        return c


def arco(a: Punto, b: Punto, curva: float, cuantos: int = 24) -> list[Punto]:
    """Puntos sobre el arco que dibuja `Lienzo.arco`."""
    largo = math.dist(a, b)
    if not curva or largo < 1e-6:
        return [(a[0] + (b[0] - a[0]) * i / cuantos, a[1] + (b[1] - a[1]) * i / cuantos) for i in range(cuantos + 1)]
    angulo = 4 * math.atan(curva)
    r = largo / 2 / math.sin(angulo / 2)
    d = r * math.cos(angulo / 2)
    c = (a[0] + b[0]) / 2 - (b[1] - a[1]) / largo * d, (a[1] + b[1]) / 2 + (b[0] - a[0]) / largo * d
    g = math.atan2(a[1] - c[1], a[0] - c[0])
    return [(c[0] + abs(r) * math.cos(g + angulo * i / cuantos), c[1] + abs(r) * math.sin(g + angulo * i / cuantos)) for i in range(cuantos + 1)]
