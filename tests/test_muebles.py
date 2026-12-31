"""Muebles dibujados con líneas sueltas, y los cuartos que se nombran por ellos."""
import math

import numpy as np
import pytest
from shapely import Point
from sinteticos import casa_con_muebles, casa_de_bloques

from electricos.extract.electrico import son_conductores
from electricos.extract.extraccion import _por_lo_que_tiene, reconocer
from electricos.extract.muebles import _peines, buscar


def caja(x, y, w, h):
    p = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    return [([a, b], False) for a, b in zip(p, p[1:], strict=False)]


def ovalo(x, y, a, b):
    return [([(x + a * math.cos(t * math.pi / 16), y + b * math.sin(t * math.pi / 16)) for t in range(33)], a == b)]


INODORO = caja(0, 0, 0.45, 0.2) + ovalo(0.225, 0.46, 0.19, 0.25)
CAMA = caja(0, 0, 1.6, 2) + caja(0.08, 1.6, 0.65, 0.35) + caja(0.87, 1.6, 0.65, 0.35)
SOFA = [x for i in range(3) for x in caja(i * 0.65, 0, 0.62, 0.62)] + caja(-0.1, 0.65, 2.1, 0.2)
COMEDOR = caja(0, 0, 1.5, 0.9) + [x for a in (0.2, 0.85) for b in (-0.4, 0.85) for x in caja(a, b, 0.45, 0.45)]
COCINA = caja(-0.2, -0.2, 0.8, 0.65) + [x for a in (0, 0.35) for b in (0, 0.25) for x in ovalo(a, b, 0.09, 0.09)]
FREGADERO = caja(0, 0, 0.84, 0.5) + caja(0.05, 0.06, 0.35, 0.36) + caja(0.44, 0.06, 0.35, 0.36)
PILA = caja(0, 0, 1.0, 0.55) + caja(0.45, 0.08, 0.45, 0.4)
GRADAS = [([(i * 0.28, 0), (i * 0.28, 1)], False) for i in range(9)]
CLOSET = caja(0, 0, 2, 0.6) + [([(0.1 + i * 0.12, 0.05), (0.12 + i * 0.12, 0.55)], False) for i in range(15)]


@pytest.mark.parametrize(("dibujo", "tipo"), [(INODORO, "inodoro"), (CAMA, "cama"), (SOFA, "sofa"), (COMEDOR, "comedor"), (COCINA, "cocina"),
                                              (FREGADERO, "fregadero"), (PILA, "pila"), (GRADAS, "gradas"), (CLOSET, "closet")])
@pytest.mark.parametrize("giro", [0, 90, 37])
def test_cada_mueble_por_su_forma(dibujo, tipo, giro):
    c, s = math.cos(math.radians(giro)), math.sin(math.radians(giro))
    girado = [([(x * c - y * s + 5, x * s + y * c + 5) for x, y in v], redondo) for v, redondo in dibujo]
    assert [m.tipo for m in buscar(girado)] == [tipo]
    # A otra escala no es ese mueble: así se sabe a qué tamaño está dibujada una casa.
    assert tipo not in {m.tipo for m in buscar([([(x * 2, y * 2) for x, y in v], r) for v, r in girado])}


LAVATORIO = [([(0.8, 0.45), (0.8, 0), (1.25, 0), (1.25, 0.4)], False)] + ovalo(1.02, 0.2, 0.17, 0.13) + [([(1.02, 0), (1.02, 0.07)], False),
             ([(1.25 - 0.45 * i / 8, 0.4 + 0.05 * i / 8) for i in range(9)], False)]
DUCHA = ovalo(-0.9, 0.5, 0.05, 0.05) + [([(-0.9 + 0.05 * a, 0.5 + 0.05 * b), (-0.9 + 0.5 * a, 0.5 + 0.6 * b)], False) for a in (-1, 1) for b in (-1, 1)]


@pytest.mark.parametrize("giro", [0, 90, 37])
def test_lo_que_acompana_al_inodoro(giro):
    c, s = math.cos(math.radians(giro)), math.sin(math.radians(giro))
    def girar(d):
        return [([(x * c - y * s, x * s + y * c) for x, y in v], r) for v, r in d]
    assert {m.tipo for m in buscar(girar(INODORO + LAVATORIO + DUCHA))} == {"inodoro", "lavatorio", "ducha"}
    assert not buscar(girar(LAVATORIO + DUCHA)), "sin inodoro cerca pueden ser cualquier cosa"


def test_lo_que_no_es_mueble():
    assert buscar([]) == []
    assert buscar(caja(0, 0, 1.6, 2)) == [], "un rectángulo del tamaño de una cama, sin almohadas"
    assert buscar(caja(0, 0, 4, 3) + caja(1, 1, 0.45, 0.2)) == []


def test_lineas_que_se_ven_en_un_solo_sentido():
    """Con las medidas al límite una línea es vecina de otra y la otra no lo es de ella."""
    a, g = [0.0, 0.0, 1.0, 0.0], math.radians(5)
    b = [0.61 - math.cos(g) / 2, 0.28 - math.sin(g) / 2, 0.61 + math.cos(g) / 2, 0.28 + math.sin(g) / 2]
    for lineas in ([a, b], [b, a]):
        assert [set(g) for g in _peines(np.array(lineas), (0.8, 1.2), (0.2, 0.35), 2, 10)] == [{0, 1}]


@pytest.mark.parametrize(("hay", "area", "tipo"), [
    ({"dormitorio", "closet"}, 14, "dormitorio"), ({"bano", "closet"}, 6, "bano"), ({"bano", "dormitorio"}, 20, None), ({"cocina"}, 12, "cocina"),
    ({"cocina"}, 45, "sala-comedor"), ({"cocina", "comedor", "sala"}, 40, "sala-comedor"), ({"closet"}, 4, "closet"), ({"closet"}, 30, None), (set(), 9, None)])
def test_el_cuarto_por_lo_que_tiene(hay, area, tipo):
    assert _por_lo_que_tiene(hay, area) == tipo


@pytest.mark.parametrize("k", [1, 2])
def test_una_casa_sin_nombres(k):
    e = reconocer(casa_con_muebles(k), "a" * 16, pistas=[])
    escala = e.niveles[0].metros_por_unidad
    assert escala.valor == 1 / k and escala.origen == "el tamaño de los muebles dibujados"
    assert sorted(r.tipo.valor for r in e.recintos if r.tipo.valor) == ["bano", "dormitorio", "dormitorio"]
    assert all(r.tipo.estado == "revisar" for r in e.recintos)
    assert sum(a.tipo == "puerta" for a in e.aberturas) == 2
    from shapely import Polygon
    camas = [m for m in e.muebles if m.tipo == "cama"]
    assert len(camas) == 2 and all(any(Polygon(r.poligono).contains(Point(m.posicion)) and r.tipo.valor == "dormitorio" for r in e.recintos) for m in camas)


def test_en_metros_aunque_el_archivo_diga_pulgadas():
    for doc in (casa_con_muebles(unidad=1), casa_de_bloques()):
        escala = reconocer(doc, "a" * 16).niveles[0].metros_por_unidad
        assert (escala.valor, escala.estado, escala.origen) == (1, "revisar", "el tamaño de los muebles dibujados")


def test_los_muebles_pegados_no_abren_ni_parten_los_cuartos():
    from shapely import Polygon
    e = reconocer(casa_de_bloques(), "a" * 16)
    cuartos = {r.tipo.valor: round(Polygon(r.poligono).area) for r in e.recintos}
    assert cuartos == {"dormitorio": 14, "cocina": 12, "cuarto-pilas": 5} and len(e.recintos) == 3, "dos camas en un mismo dormitorio"
    assert sum(a.tipo == "puerta" for a in e.aberturas) == 2, "arcos de 84 y 95 grados"
    assert any(a.tipo == "ventana" and 5 < a.extremos[0][0] < 7 for a in e.aberturas), "la que está sobre el fregadero"


TIERRA = "M30 80L70 80M37 86L63 86M43 92L57 92M48 98L52 98"


@pytest.mark.parametrize(("trazo", "son"), [("M30 0L30 70M50 0L50 80M70 0L70 70" + TIERRA, True), ("M30 0L30 70M50 0L50 80M70 0L70 70", False),
                                            ("M50 0L50 80" + TIERRA, False), ("M0 0L100 0M0 50L100 50M0 0L0 50M100 0L100 50", False), ("", False)])
def test_las_rayas_de_los_conductores(trazo, son):
    assert son_conductores(trazo) == son
