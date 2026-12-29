"""El esquema JSON y los modelos aceptan y rechazan lo mismo."""
import copy
import json

import pytest
from esquema_util import PROYECTO, REGLA, leer, validador
from jsonschema import Draft202012Validator
from pydantic import ValidationError

from electricos.modelo import Proyecto, Regla, esquemas

EJEMPLO = leer("esquema/ejemplos/proyecto_sintetico.json")
BORRADOR = {"id": "gfci", "version": 1, "norma": "codigo-electrico-cr", "edicion": "por confirmar", "articulo": None,
            "descripcion": "Dónde se exige GFCI", "parametros": {}, "estado": "borrador", "aprobada_por": None,
            "fecha_aprobacion": None, "pruebas": []}
APROBADA = {**BORRADOR, "estado": "aprobada", "articulo": "X", "aprobada_por": "ing-1",
            "fecha_aprobacion": "2026-01-01", "pruebas": ["caso-1"]}


def acepta(modelo, datos):
    try:
        modelo.desde_json(json.dumps(datos))
        return True
    except ValidationError:
        return False


def test_esquemas_al_dia():
    """Si falla: ejecutar `electricos esquema`."""
    assert esquemas() == {"proyecto.schema.json": PROYECTO, "regla.schema.json": REGLA}
    for e in (PROYECTO, REGLA):
        Draft202012Validator.check_schema(e)


def test_ejemplo_valido():
    assert [e.message for e in validador().iter_errors(EJEMPLO)] == []
    p = Proyecto.desde_json(json.dumps(EJEMPLO))
    assert Proyecto.desde_json(p.model_dump_json()) == p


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
    assert not acepta(Proyecto, proyecto)


@pytest.mark.parametrize("cambio", [
    pytest.param(poner(["dispositivos", 0, "circuito_id"], "C9"), id="circuito inexistente"),
    pytest.param(poner(["dispositivos", 1, "controla"], ["D9"]), id="luminaria inexistente"),
    pytest.param(poner(["recintos", 1, "id"], "R1"), id="id repetido"),
    pytest.param(poner(["tableros", 0, "alimentado_por"], "T1"), id="tablero alimentado por sí mismo"),
])
def test_rechaza_referencias_rotas(cambio):
    """Solo el modelo puede comprobarlo; JSON Schema no lo expresa."""
    proyecto = copy.deepcopy(EJEMPLO)
    cambio(proyecto)
    assert not acepta(Proyecto, proyecto)


def test_regla_borrador_y_aprobada():
    v = Draft202012Validator(REGLA)
    for buena in (BORRADOR, APROBADA):
        assert v.is_valid(buena) and acepta(Regla, buena)
    malas = [{**APROBADA, k: None} for k in ("articulo", "aprobada_por", "fecha_aprobacion")]
    for mala in (*malas, {**APROBADA, "pruebas": []}, {**BORRADOR, "aprobada_por": "ing-1"}):
        assert not v.is_valid(mala) and not acepta(Regla, mala)
