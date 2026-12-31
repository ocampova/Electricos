"""Muebles dibujados con líneas sueltas, reconocidos por su forma y su tamaño real.

Cada mueble se describe por lo que lo distingue: el tanque y el óvalo de un inodoro, las almohadas en un extremo de la
cama, los cuatro quemadores, los cojines en fila de un sofá. Lo dudoso no se nombra. Todo va en metros.
"""
import math
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

import numpy as np
import shapely
from shapely import Point, Polygon

MAYOR = 2.4  # una pieza más larga es un muro, un mostrador o una cota
MAX_PIEZAS = 40_000
TOCA = 0.012
MAYOR_GRUPO = 8  # m
JUNTO_AL_INODORO = 2.5  # m: hasta dónde se busca lo demás del baño
MAX_GRUPO = 6000  # piezas: más es un achurado


@dataclass
class Suelto:
    tipo: str
    zona: Polygon
    piezas: list[int]  # las líneas de adentro: una orilla puede ser también la cara de un muro


@dataclass
class _Cara:
    p: Polygon
    centro: np.ndarray
    u: np.ndarray  # dirección del lado largo
    a: float  # lado largo
    b: float  # lado corto
    lleno: float  # área sobre la de su rectángulo: 1 un rectángulo, 0,785 un óvalo


def _cara(p: Polygon) -> _Cara | None:
    p = Polygon(p.exterior) if isinstance(p, Polygon) else p
    r = p.minimum_rotated_rectangle
    if not isinstance(r, Polygon) or r.area < 1e-6:
        return None
    v = np.array(r.exterior.coords)
    x, y = v[1] - v[0], v[2] - v[1]
    if np.hypot(*x) < np.hypot(*y):
        x, y = y, x
    a, b = np.hypot(*x), np.hypot(*y)
    return _Cara(p, np.array(r.centroid.coords[0]), x / a, a, b, p.area / r.area)


def _es(c: _Cara, a: tuple[float, float], b: tuple[float, float], lleno: tuple[float, float]) -> bool:
    return a[0] <= c.a <= a[1] and b[0] <= c.b <= b[1] and lleno[0] <= c.lleno <= lleno[1]


def _grupos(lineas: np.ndarray, ids: np.ndarray) -> list[np.ndarray]:
    """Las piezas que se tocan."""
    padre = np.arange(len(ids))

    def raiz(k: int) -> int:
        while padre[k] != k:
            padre[k] = padre[padre[k]]
            k = padre[k]
        return k
    i, j = shapely.STRtree(lineas[ids]).query(lineas[ids], predicate="dwithin", distance=TOCA)
    for x, y in zip(i[i < j], j[i < j], strict=True):
        padre[raiz(x)] = raiz(y)
    salida = defaultdict(list)
    for k in range(len(ids)):
        salida[raiz(k)].append(ids[k])
    return [np.array(g) for g in salida.values()]


def _caras(lineas) -> list[_Cara]:
    red = shapely.union_all(shapely.set_precision(lineas, 0.004))
    return [c for p in shapely.get_parts(shapely.polygonize([red])) if p.area > 0.004 and (c := _cara(p))]


def _pares(cs: list[_Cara], tolerancia: float) -> list[tuple[_Cara, _Cara]]:
    """Dos piezas casi iguales, una junto a la otra."""
    if len(cs) < 2:
        return []
    ps = [c.p for c in cs]
    i, j = shapely.STRtree(ps).query(ps, predicate="dwithin", distance=0.35)
    return [(cs[x], cs[y]) for x, y in zip(i, j, strict=True)
            if x < y and abs(cs[x].a - cs[y].a) < tolerancia and abs(cs[x].b - cs[y].b) < tolerancia]


def _camas(rectos: list[_Cara]) -> list[Polygon]:
    """Un rectángulo del tamaño de una cama con las almohadas en un solo extremo."""
    almohadas = [c for c in rectos if _es(c, (0.45, 1.0), (0.2, 0.55), (0.85, 1.01)) and c.a > 1.3 * c.b]
    juegos = [(x, y) for x, y in _pares(almohadas, 0.08) if abs(x.u @ y.u) > 0.98 and abs((x.centro - y.centro) @ x.u) > 0.8 * x.a]
    juegos += [(x,) for x in almohadas]
    cuerpos = [c for c in rectos if _es(c, (1.35, 2.3), (0.8, 2.1), (0.95, 1.01))]
    salida = []
    for juego in juegos:
        cabecera = shapely.union_all([x.p for x in juego])
        a = juego[0].u
        largo = np.array([-a[1], a[0]])
        for c in cuerpos:
            if max(abs(c.u @ a), abs(c.u @ largo)) < 0.99 or c.p.distance(cabecera) > 0.05:
                continue
            v = shapely.get_coordinates(shapely.union_all([cabecera, c.p]).convex_hull)
            x, y = v @ a, v @ largo
            ancho, fondo = np.ptp(x), np.ptp(y)
            if not (1.7 <= fondo <= 2.3 and (0.8 <= ancho <= 1.25 if len(juego) == 1 else 1.2 <= ancho <= 2.1)):
                continue
            medio = [(q.centro @ largo - (y.min() + y.max()) / 2) / fondo for q in juego]
            eje = abs(np.mean([q.centro @ a for q in juego]) - (x.min() + x.max()) / 2)
            if (min(medio) > 0.25 or max(medio) < -0.25) and eje < 0.15:
                salida.append(shapely.union_all([cabecera, c.p]).convex_hull)
    return salida


def _inodoro(caras: list[_Cara]) -> Polygon | None:
    """Un óvalo con un tanque atrás, atravesado."""
    ovalos = [c for c in caras if _es(c, (0.3, 0.62), (0.25, 0.48), (0.68, 0.9))]
    tanques = [c for c in caras if _es(c, (0.33, 0.62), (0.1, 0.28), (0.85, 1.01))]
    for o in ovalos:
        for t in tanques:
            d = t.centro - o.centro
            n = float(np.hypot(*d))
            if 0.2 <= n <= 0.62 and abs(np.dot(d / n, t.u)) < 0.2 and not o.p.contains(Point(t.centro)):
                junto = shapely.union_all([o.p, t.p])
                forma = _cara(junto.convex_hull)
                if forma and _es(forma, (0.55, 0.9), (0.33, 0.62), (0.7, 1.01)):
                    return junto.convex_hull
    return None


def _del_bano(piezas, lineas, lado, circulos, inodoro: Polygon) -> list[tuple[str, Polygon]]:
    """Lo que acompaña a un inodoro: un mueble chico con curvas es el lavatorio, y un desagüe con las líneas del desnivel, la ducha."""
    c, salida = inodoro.centroid, []
    cerca = np.flatnonzero((lado <= 1.7) & (lado > 0.005) & (shapely.distance(lineas, c) < JUNTO_AL_INODORO))
    fuera = np.array([k for k in cerca if lado[k] <= 0.8 and not inodoro.buffer(0.02).contains(lineas[k])], int)
    for g in _grupos(lineas, fuera) if len(fuera) else ():
        silueta = _cara(shapely.geometrycollections(list(lineas[g])).convex_hull) if len(g) >= 4 else None
        if silueta and _es(silueta, (0.38, 0.65), (0.28, 0.5), (0.75, 0.99)) and any(len(piezas[k][0]) > 2 for k in g) and not silueta.p.intersects(inodoro):
            salida.append(("lavatorio", silueta.p))
    for _, q, r in circulos:
        if 0.02 <= r <= 0.1 and q.distance(c) < JUNTO_AL_INODORO:
            rayos = [k for k in cerca if len(v := piezas[k][0]) == 2 and lado[k] >= 0.3 and min(q.distance(Point(x)) for x in v) < r + 0.03]
            if len(rayos) >= 3 and (z := shapely.union_all(lineas[rayos]).convex_hull).area > 0.4:
                salida.append(("ducha", z))
    return salida


def _sofas(rectos: list[_Cara]) -> list[Polygon]:
    """Dos o más cojines iguales en fila, con el respaldo a lo largo."""
    cojines = [c for c in rectos if _es(c, (0.45, 0.95), (0.4, 0.8), (0.9, 1.01)) and c.a < 1.5 * c.b]
    respaldos = [c for c in rectos if _es(c, (1.0, 3.2), (0.08, 0.35), (0.85, 1.01))]
    salida = []
    for x, y in _pares(cojines, 0.06):
        d = y.centro - x.centro
        n = float(np.hypot(*d))
        if not 0.45 <= n <= 1.0:
            continue
        asiento = shapely.union_all([x.p, y.p]).convex_hull
        for r in respaldos:
            if abs(r.u @ d) > 0.98 * n and r.a > 1.6 * n and r.p.distance(asiento) < 0.15 and not asiento.contains(Point(r.centro)):
                salida.append(shapely.union_all([asiento, r.p]).convex_hull)
    return salida


def _lavado(caras: list[_Cara]) -> tuple[str, Polygon] | None:
    """Un mueble alargado con dos pilas adentro es un fregadero; con una sola, a un lado, una pila de lavar."""
    pilas = [c for c in caras if _es(c, (0.26, 0.6), (0.2, 0.5), (0.8, 1.01))]
    pila = None
    for m in caras:
        if not _es(m, (0.65, 1.3), (0.38, 0.65), (0.9, 1.01)):
            continue
        suyas = [c for c in pilas if m.p.contains(c.p) and c.p.area < 0.6 * m.p.area]
        x = [(c.centro - m.centro) @ m.u for c in suyas]
        if any(abs(p - q) > 0.26 for p in x for q in x):
            return "fregadero", m.p
        if x and min(abs(p) for p in x) > 0.1:
            pila = "pila", m.p
    return pila


def _comedor_junto(silueta: _Cara, caras: list[_Cara]) -> bool:
    """La mesa con sus sillas metidas: piezas iguales que se repiten a los dos lados del centro."""
    if not _es(silueta, (1.2, 3.4), (1.1, 2.4), (0.6, 1.01)):
        return False
    sillas = [c for c in caras if _es(c, (0.35, 0.62), (0.12, 0.6), (0.8, 1.01)) and math.dist(c.centro, silueta.centro) > 0.4]
    for c in sillas:
        iguales = [o for o in sillas if abs(o.a - c.a) < 0.05 and abs(o.b - c.b) < 0.05]
        reflejo = [o for o in iguales if any(math.dist(2 * silueta.centro - o.centro, q.centro) < 0.12 for q in iguales)]
        if len({tuple(np.round(o.centro / 0.2)) for o in reflejo}) >= 4:
            return True
    return False


def _peines(p: np.ndarray, largo: tuple[float, float], paso: tuple[float, float], minimo: int, giro: float) -> list[np.ndarray]:
    """Filas de líneas casi paralelas, una al lado de la otra."""
    d = p[:, 2:] - p[:, :2]
    n = np.hypot(*d.T)
    ids = np.flatnonzero((n >= largo[0]) & (n <= largo[1]))
    if len(ids) < minimo:
        return []
    u, c = d[ids] / n[ids, None], (p[ids, :2] + p[ids, 2:]) / 2
    i, j = shapely.STRtree(shapely.points(c)).query(shapely.points(c), predicate="dwithin", distance=paso[1] * 1.15)
    v = c[j] - c[i]
    lejos = np.abs(v[:, 0] * -u[i, 1] + v[:, 1] * u[i, 0])
    corrido = np.abs(np.einsum("ij,ij->i", v, u[i]))
    bien = (i != j) & (lejos >= paso[0]) & (lejos <= paso[1]) & (corrido < 0.12) & (np.abs(n[ids][i] - n[ids][j]) < 0.12)
    bien &= np.abs(u[i, 0] * u[j, 1] - u[i, 1] * u[j, 0]) < math.sin(math.radians(giro))
    vecinos = defaultdict(list)
    for x, y in zip(i[bien], j[bien], strict=True):
        vecinos[x].append(y)
    visto, salida = set(), []
    for k in vecinos:
        if k in visto:
            continue
        cola, grupo = [k], []
        visto.add(k)
        while cola:
            x = cola.pop()
            grupo.append(x)
            for y in vecinos.get(x, ()):  # con las medidas al límite, x puede ver a y sin que y vea a x
                if y not in visto:
                    visto.add(y)
                    cola.append(y)
        lugares = c[grupo] @ np.array([-u[k][1], u[k][0]])
        if len(np.unique(np.round(lugares / paso[0]))) >= minimo:  # la misma línea repetida cuenta una vez
            salida.append(ids[grupo])
    return salida


def _comedor(sillas: list[_Cara], mesas: list[_Cara]) -> list[Polygon]:
    """Una mesa con cuatro sillas o más alrededor."""
    salida = []
    for m in sorted(mesas, key=lambda c: -c.p.area):
        alrededor = [s for s in sillas if s.p.distance(m.p) < 0.35 and not m.p.contains(Point(s.centro))]
        lados = {tuple(np.sign(np.round([(s.centro - m.centro) @ m.u / m.a, (s.centro - m.centro) @ np.array([-m.u[1], m.u[0]]) / m.b]))) for s in alrededor}
        if len(alrededor) >= 4 and len(lados) >= 2 and not any(z.intersects(m.p) for z in salida):
            salida.append(shapely.union_all([m.p, *(s.p for s in alrededor)]).convex_hull)
    return salida


def buscar(piezas: list[tuple[list[tuple[float, float]], bool]]) -> list[Suelto]:
    """`piezas`: cada línea o curva del dibujo, y si es un círculo completo."""
    if not piezas or len(piezas) > MAX_PIEZAS:
        return []
    cuantos = [len(v) for v, _ in piezas]
    lineas = shapely.linestrings(np.concatenate([np.asarray(v, float) for v, _ in piezas]), indices=np.repeat(np.arange(len(piezas)), cuantos))
    cajas = shapely.bounds(lineas)
    lado = np.maximum(cajas[:, 2] - cajas[:, 0], cajas[:, 3] - cajas[:, 1])
    ids = np.flatnonzero((lado <= MAYOR) & (lado > 0.005))
    if not len(ids):
        return []
    circulos = [(k, Point((cajas[k, 0] + cajas[k, 2]) / 2, (cajas[k, 1] + cajas[k, 3]) / 2), lado[k] / 2) for k in ids if piezas[k][1]]
    salida: list[Suelto] = []
    arbol = shapely.STRtree(lineas)

    def agregar(tipo: str, zona: Polygon) -> None:
        if not any(s.tipo == tipo and s.zona.intersection(zona).area > 0.3 * min(s.zona.area, zona.area) for s in salida):
            salida.append(Suelto(tipo, zona, [int(k) for k in arbol.query(zona.buffer(-0.03), predicate="contains")]))

    sillas, mesas, rectos, redondos = [], [], [], []
    grupos = _grupos(lineas, ids)
    for g in [g for g in grupos if np.ptp(cajas[g][:, [0, 2]]) > MAYOR_GRUPO or np.ptp(cajas[g][:, [1, 3]]) > MAYOR_GRUPO]:
        if len(chicas := g[lado[g] <= 0.8]):  # muebles unidos por los muros que tocan
            grupos += _grupos(lineas, chicas)
    for g in grupos:
        x0, y0 = cajas[g, :2].min(0)
        x1, y1 = cajas[g, 2:].max(0)
        ancho, alto = x1 - x0, y1 - y0
        if len(g) > MAX_GRUPO or max(ancho, alto) < 0.1 or max(ancho, alto) > MAYOR_GRUPO:
            continue
        silueta = _cara(shapely.geometrycollections(list(lineas[g])).convex_hull) if len(g) > 1 else None
        if silueta and _es(silueta, (0.1, 0.3), (0.1, 0.3), (0.76, 0.81)) and silueta.b > 0.9 * silueta.a:
            redondos.append(Point(silueta.centro))
        if max(ancho, alto) < 0.3:
            continue
        # Lo dibujado adentro sin tocar el borde (almohadas, desagües) también cuenta.
        dentro = arbol.query(shapely.box(x0 - 0.01, y0 - 0.01, x1 + 0.01, y1 + 0.01), predicate="contains")
        dentro = dentro[lado[dentro] <= MAYOR]
        if len(dentro) > MAX_GRUPO:
            continue
        caras = _caras(lineas[dentro])
        redondos += [Point(c.centro) for c in caras if _es(c, (0.1, 0.3), (0.1, 0.3), (0.76, 0.81)) and c.b > 0.9 * c.a]
        rectos += [c for c in (silueta, *caras) if c and c.a >= 0.4 and c.lleno >= 0.85]
        if z := _inodoro(caras):
            agregar("inodoro", z)
        if z := _lavado(caras):
            agregar(*z)
        if silueta and _comedor_junto(silueta, caras):
            agregar("comedor", silueta.p)
        if silueta and _es(silueta, (0.38, 0.62), (0.36, 0.58), (0.8, 1.01)):
            sillas.append(silueta)
        mesas += [c for c in (silueta, *caras) if c and _es(c, (0.75, 2.6), (0.7, 1.3), (0.75, 1.01))]
    for i in [s.zona for s in salida if s.tipo == "inodoro"]:
        for tipo, z in _del_bano(piezas, lineas, lado, circulos, i):
            agregar(tipo, z)
    for z in _camas(rectos):
        agregar("cama", z)
    for z in _sofas(rectos):
        agregar("sofa", z)

    redondos += [p for k, p, r in circulos if 0.05 <= r <= 0.15]
    unicos: list[Point] = []
    for p in redondos:  # las orillas de una misma hornilla
        if all(p.distance(q) > 0.03 for q in unicos):
            unicos.append(p)
    for p in unicos:
        cerca = [q for q in unicos if 0.12 <= p.distance(q) <= 0.7]
        for tres in combinations(cerca, 3) if len(cerca) <= 8 else ():
            cuatro = shapely.multipoints([(q.x, q.y) for q in (p, *tres)])
            zona = cuatro.minimum_rotated_rectangle
            if isinstance(zona, Polygon) and (c := _cara(zona)) and _es(c, (0.2, 0.55), (0.18, 0.42), (0.9, 1.01)) and cuatro.convex_hull.area > 0.85 * zona.area:
                agregar("cocina", zona.buffer(0.15, join_style="mitre"))
    for z in _comedor(sillas, mesas):
        agregar("comedor", z)

    rectas = np.array([(*v[0], *v[-1]) if len(v) == 2 else (0, 0, 0, 0) for v, _ in piezas])
    for tipo, largo, paso, minimo, giro in (("closet", (0.35, 0.68), (0.05, 0.34), 7, 25), ("pila", (0.22, 0.45), (0.02, 0.055), 7, 2),
                                            ("gradas", (0.7, 1.6), (0.23, 0.34), 5, 2)):
        for g in _peines(rectas, largo, paso, minimo, giro):
            zona = shapely.multilinestrings(rectas[g].reshape(-1, 2, 2)).minimum_rotated_rectangle
            if isinstance(zona, Polygon) and (tipo != "closet" or max(_cara(zona).a, 0) >= 1.0):
                agregar(tipo, zona)
    return salida
