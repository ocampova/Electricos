"""El plano de ubicación: calles, lote y coordenadas, con el norte hacia arriba."""
import math

import shapely
from ezdxf.enums import TextEntityAlignment as TA
from shapely import LineString, box

from electricos.diseno.cuadros import REVISAR, numero
from electricos.diseno.lienzo import Lienzo
from electricos.modelo import Punto
from electricos.ubicacion import Ubicacion, centro

LADO = 20.0  # m en el modelo: 400 mm en la lámina a 1:50, así cada ancho da una escala redonda
CALLE = 0.35  # la mitad del ancho con que se dibuja una calle
ANCHO, ALTO = LADO + 9.0, LADO + 1.6
CAPA = "ubicacion"
L = 0.2


def escala(u: Ubicacion) -> int:
    return round(u.ancho_m / LADO * 50)


def filas(u: Ubicacion) -> list[list[str]]:
    c = u.crtm05
    return [["PROVINCIA", u.provincia], ["CANTÓN", u.canton], ["DISTRITO", u.distrito], ["DIRECCIÓN", u.senas], ["PLANO CATASTRADO", u.catastro],
            ["FOLIO REAL", u.finca], ["ESTE, CRTM05", c and f"{numero(c[0], 2)} m"], ["NORTE, CRTM05", c and f"{numero(c[1], 2)} m"]]


def cuadro(u: Ubicacion) -> list[list[str]]:
    return [[a, (b or REVISAR).upper() if not b or not a.endswith("CRTM05") else b] for a, b in filas(u)]


def dibujar(z: Lienzo, u: Ubicacion) -> None:
    """Hacia abajo desde (0, 0)."""
    k, y0 = LADO / u.ancho_m, -0.8 - LADO

    def t(q: Punto) -> Punto:
        return LADO / 2 + q[0] * k, y0 + LADO / 2 + q[1] * k

    def txt(s: str, q: Punto, alto: float = L, al: TA = TA.MIDDLE_LEFT, **o) -> None:
        z.texto(s, q, alto, CAPA, al, color=1 if REVISAR in s else 256, **o)
    marco = box(0, y0, LADO, y0 + LADO)
    txt(f"PLANO DE UBICACIÓN, ESCALA 1:{numero(escala(u))}", (0, -0.3), L * 1.4)
    z.linea(*list(marco.exterior.coords)[:-1], capa=CAPA, cerrar=True, grosor=35)

    # Las calles se unen antes de trazar el borde, para que los cruces queden limpios.
    ejes = [(v, LineString([t(q) for q in v.puntos])) for v in u.vias]
    ejes = [(v, e) for v, e in ejes if e.length > 0]
    if ejes:
        bordes = shapely.union_all([e.buffer(CALLE, cap_style="flat", join_style="round", quad_segs=4) for _, e in ejes]).boundary.intersection(marco.buffer(-1e-6))
        for parte in shapely.get_parts(shapely.line_merge(bordes) if bordes.geom_type == "MultiLineString" else bordes):
            if parte.geom_type in ("LineString", "LinearRing"):
                z.linea(*parte.coords, capa=CAPA)
    else:
        txt(f"{REVISAR}: FALTAN LAS CALLES", (LADO / 2, y0 + 1), al=TA.MIDDLE_CENTER)
    for v, e in ejes:
        tramos = [LineString(p) for parte in shapely.get_parts(e.intersection(marco)) if parte.geom_type == "LineString" for p in zip(parte.coords, parte.coords[1:])]
        if not v.nombre.strip() or not tramos:
            continue
        a, b = max(tramos, key=lambda s: s.length).coords
        g = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
        g = g - 180 if g > 90 else g + 180 if g <= -90 else g
        cabe = math.dist(a, b) / (len(v.nombre) * L * 0.95)
        txt(v.nombre.strip().upper(), ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), al=TA.MIDDLE_CENTER, giro=g, ancho=round(max(0.5, min(1, cabe)), 2))

    dentro = [r for r in u.referencias if marco.contains(shapely.Point(t(r.punto)))]
    for r in dentro:
        x, y = t(r.punto)
        z.circulo((x, y), 0.1, CAPA)
        izquierda = x > LADO * 0.7
        txt(r.nombre.strip().upper(), (x + (-0.22 if izquierda else 0.22), y), al=TA.MIDDLE_RIGHT if izquierda else TA.MIDDLE_LEFT)
    cx, cy = t(centro(u))
    lote = box(cx - 0.2, cy - 0.2, cx + 0.2, cy + 0.2)
    if u.lote:
        puntos = [t(q) for q in u.lote]
        z.relleno(puntos, CAPA)
        z.linea(*puntos, capa=CAPA, cerrar=True, grosor=50)
        lote = shapely.MultiPoint(puntos).envelope
    else:
        z.linea((cx - 0.2, cy), (cx + 0.2, cy), capa=CAPA, grosor=50)
        z.linea((cx, cy - 0.2), (cx, cy + 0.2), capa=CAPA, grosor=50)
    # El rótulo va al lado del lote que quede más lejos de las calles y de los demás rótulos.
    x0, abajo, x1, arriba = lote.bounds
    ancho, alto = 1.0, 0.15
    ocupado = shapely.union_all([e.buffer(CALLE) for _, e in ejes] + [LineString([t(r.punto), (t(r.punto)[0] + 1.5, t(r.punto)[1])]).buffer(L) for r in dentro])
    lados = [(cx, arriba + 0.25), (cx, abajo - 0.25), (x1 + 0.15 + ancho, cy), (x0 - 0.15 - ancho, cy)]
    cajas = [(q, box(q[0] - ancho, q[1] - alto, q[0] + ancho, q[1] + alto)) for q in lados]
    libre = {q: 0.3 if not ejes and not dentro else min(0.3, c.distance(ocupado)) - (0 if marco.contains(c) else 1) for q, c in cajas}
    txt("PROYECTO", max(lados, key=lambda q: libre[q]), L * 1.2, TA.MIDDLE_CENTER)

    if c := u.crtm05:  # marcas de la cuadrícula en el borde
        paso = {100: 20, 200: 50, 400: 100, 1000: 200}[u.ancho_m]
        for eje, valor, propio in ((0, c[0], cx), (1, c[1], cy - y0)):
            desde = valor - propio / k
            for m in range(math.ceil(desde / paso) * paso, math.floor(desde + u.ancho_m) + 1, paso):
                p = (m - desde) * k
                if not 0.5 < p < LADO - 0.5:
                    continue
                if eje:
                    z.linea((LADO, y0 + p), (LADO + 0.12, y0 + p), capa=CAPA)
                    txt(f"{numero(m)} N", (LADO + 0.2, y0 + p), 0.14)
                else:
                    z.linea((p, y0), (p, y0 - 0.12), capa=CAPA)
                    txt(f"{numero(m)} E", (p, y0 - 0.28), 0.14, TA.MIDDLE_CENTER)

    nx, ny = LADO - 0.9, y0 + LADO - 1.9  # el norte
    z.linea((nx, ny), (nx - 0.33, ny - 0.3), (nx, ny + 0.9), (nx + 0.33, ny - 0.3), capa=CAPA, cerrar=True)
    z.relleno([(nx, ny), (nx - 0.33, ny - 0.3), (nx, ny + 0.9)], CAPA)
    txt("N", (nx, ny + 1.2), L * 1.4, TA.MIDDLE_CENTER)


def notas(u: Ubicacion) -> list[str]:
    return ["CROQUIS HECHO A MANO SOBRE UN MAPA: EL ANCHO DE LAS CALLES ES ESQUEMÁTICO.",
            *(["COORDENADAS DEL CENTRO DEL LOTE. COMPRUÉBELAS CONTRA EL PLANO CATASTRADO."] if u.lote and u.coordenadas else
              ["COORDENADAS DE LA MARCA «PROYECTO». COMPRUÉBELAS CONTRA EL PLANO CATASTRADO."] if u.coordenadas else [])]
