"""El espacio chico por donde se entra a los dormitorios y al baño es parte de la sala, no un cuarto sin nombre."""
import pytest
from shapely import Point, Polygon
from sinteticos import casa_con_vestibulo

from electricos.diseno.propuesta import proponer
from electricos.extract.extraccion import reconocer
from electricos.extract.repetidas import IGUAL, Casa, semejanza
from electricos.flujo.revisiones import campos_nuevos
from electricos.modelo import Archivo, Proyecto

VESTIBULO = Point(3.5, 3.9)


def leer(**mas):
    e = reconocer(casa_con_vestibulo(**mas), "arq")
    x0, y0 = e.niveles[0].origen_archivo
    return e, {r.tipo.valor: r for r in e.recintos}, Point(VESTIBULO.x - x0, VESTIBULO.y - y0)


@pytest.mark.parametrize("capa", ["0", "MUROS"])
def test_es_parte_de_la_sala(capa):
    e, cuartos, q = leer(capa=capa)
    assert sorted(str(r.tipo.valor) for r in e.recintos) == ["bano", "dormitorio", "dormitorio", "sala-comedor"]
    sala = cuartos["sala-comedor"]
    assert Polygon(sala.poligono).is_valid and Polygon(sala.poligono).contains(q)
    assert sum(a.tipo == "puerta" and sala.id in a.recintos for a in e.aberturas) == 4 and not any(a.tipo == "vano" for a in e.aberturas)


@pytest.mark.parametrize("mas", [{"largo": 3.4}, {"puertas": 1}])
def test_lo_que_no_es_vestibulo(mas):
    """Un pasillo largo, o un espacio por donde solo se entra a un cuarto, lo decide una persona."""
    e, cuartos, q = leer(capa="MUROS", **mas)
    assert not Polygon(cuartos["sala-comedor"].poligono).contains(q)
    assert any(r.tipo.valor is None and Polygon(r.poligono).contains(q) for r in e.recintos)


def test_lleva_su_luz():
    e, cuartos, q = leer()
    campos = campos_nuevos("p") | {"archivos": [Archivo(id="arq", rol="arquitectonico", formato="dxf", sha256="0" * 64)]}
    p = Proyecto(**proponer(campos | {k: getattr(e, k) for k in ("niveles", "recintos", "aberturas", "muebles")}))
    luces = [d for d in p.dispositivos if d.tipo == "luz" and d.recinto_id == cuartos["sala-comedor"].id]
    assert sum(Point(d.posicion).distance(q) < 0.6 for d in luces) == 1 and len(luces) > 1


def test_la_copia_sin_puertas_es_la_misma_casa():
    """Sin las puertas dibujadas, el vestíbulo queda aparte. Sigue siendo la misma casa."""
    def casa(juntos):
        forma = {tuple(r.poligono): Polygon(r.poligono) for r in leer(capa="MUROS", puertas=3 if juntos else 1)[0].recintos}
        return Casa("n1" if juntos else "n2", list(forma.values()), set(), 10 if juntos else 4, False)
    a, b = casa(True), casa(False)
    assert len(a.cuartos) + 1 == len(b.cuartos) and semejanza(a, b) >= IGUAL
