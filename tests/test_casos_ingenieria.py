"""Casos con resultados que aprueba un ingeniero. Los pendientes se omiten, nunca cuentan como aprobados."""
import copy

import pytest
from casos_util import cargar, comparar, errores

from electricos.calculo import calcular

CASOS = cargar()
por_id = pytest.mark.parametrize("caso", CASOS, ids=[c["id"] for c in CASOS])


@por_id
def test_resultado_aprobado(caso):
    if caso["aprobacion"]["estado"] != "aprobado":
        pytest.skip("pendiente de aprobación de un ingeniero")
    comparar(calcular(caso["entrada"]), caso["esperado"])


@por_id
def test_caso_bien_formado(caso):
    assert errores(caso) == []
    servicio = caso["entrada"]["servicio"]
    assert (servicio["volts_fase_neutro"], servicio["volts_fase_fase"]) == (120, 240)
    circuitos = caso["entrada"]["circuitos"]
    assert set(caso["esperado"]["circuitos"]) == {c["id"] for c in circuitos}
    for c in circuitos:
        assert c["volts"] == {1: 120, 2: 240}[len(c["fases"])]
        assert isinstance(c["con_neutro"], bool)


def test_ids_unicos():
    assert len({c["id"] for c in CASOS}) == len(CASOS)


def test_no_se_aprueba_un_caso_incompleto():
    caso = copy.deepcopy(CASOS[0])
    caso["aprobacion"]["estado"] = "aprobado"
    encontrados = errores(caso)
    assert "falta aprobacion.ingeniero" in encontrados
    assert "sin valor: esperado.principal.amperios" in encontrados
    assert "sin valor: entrada.condiciones.material_conductor" in encontrados
    assert "sin valor: entrada.circuitos[0].continua" in encontrados


def test_comparar_detecta_diferencias():
    esperado = {"principal": {"corriente_a": 100.0, "calibre_fase": "x"}}
    comparar({"principal": {"corriente_a": 100.4, "calibre_fase": "x"}}, esperado)
    for malo in ({"corriente_a": 101.0, "calibre_fase": "x"}, {"corriente_a": 100.0, "calibre_fase": "y"}, {}):
        with pytest.raises(AssertionError):
            comparar({"principal": malo}, esperado)
