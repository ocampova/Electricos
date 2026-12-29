import copy

import pytest
from esquema_util import PROYECTO, REGLA, leer, validador
from jsonschema import Draft202012Validator

EJEMPLO = leer("esquema/ejemplos/proyecto_sintetico.json")
BORRADOR = {"id": "gfci", "version": 1, "norma": "codigo-electrico-cr", "edicion": "por confirmar", "articulo": None,
            "descripcion": "Dónde se exige GFCI", "parametros": {}, "estado": "borrador", "aprobada_por": None,
            "fecha_aprobacion": None, "pruebas": []}
APROBADA = {**BORRADOR, "estado": "aprobada", "articulo": "X", "aprobada_por": "ing-1",
            "fecha_aprobacion": "2026-01-01", "pruebas": ["caso-1"]}


@pytest.mark.parametrize("esquema", [PROYECTO, REGLA])
def test_esquema_correcto(esquema):
    Draft202012Validator.check_schema(esquema)


def test_ejemplo_valido():
    assert [e.message for e in validador().iter_errors(EJEMPLO)] == []


def poner(ruta, valor):
    def cambio(p):
        *padres, ultimo = ruta
        for k in padres:
            p = p[k]
        p[ultimo] = valor
    return cambio


@pytest.mark.parametrize("cambio", [
    pytest.param(poner(["circuitos", 0, "carga_w", "estado"], "confirmado"), id="dato vacío no puede estar confirmado"),
    pytest.param(poner(["circuitos", 0, "volts"], 127), id="solo 120 o 240 V"),
    pytest.param(poner(["circuitos", 1, "fases"], ["A"]), id="240 V necesita dos fases"),
    pytest.param(poner(["circuitos", 0, "fases"], ["A", "B"]), id="120 V usa una fase"),
    pytest.param(poner(["resultados", "circuitos", "C1", "interruptor_a"],
                       {"valor": 20, "estado": "aprobado", "reglas": []}), id="resultado aprobado sin reglas"),
    pytest.param(poner(["resultados", "circuitos", "C1", "interruptor_a"],
                       {"valor": None, "estado": "revisar", "reglas": []}), id="revisar sin motivo"),
    pytest.param(poner(["aprobaciones"], []), id="las aprobaciones no van en el JSON"),
    pytest.param(poner(["propietario"], "x"), id="sin datos personales"),
    pytest.param(poner(["validaciones", 0, "resultado"], "ok"), id="resultado fuera de lista"),
])
def test_rechaza(cambio):
    proyecto = copy.deepcopy(EJEMPLO)
    cambio(proyecto)
    assert not validador().is_valid(proyecto)


def test_regla_borrador_y_aprobada():
    v = Draft202012Validator(REGLA)
    assert v.is_valid(BORRADOR) and v.is_valid(APROBADA)
    for falta in ("articulo", "aprobada_por", "fecha_aprobacion"):
        assert not v.is_valid({**APROBADA, falta: None})
    assert not v.is_valid({**APROBADA, "pruebas": []})
    assert not v.is_valid({**BORRADOR, "aprobada_por": "ing-1"})
