"""Casos con resultados que aprueba un ingeniero. Los pendientes se omiten, nunca cuentan como aprobados."""
import copy
import json

import pytest
from casos_util import cargar, comparar, errores
from esquema_util import PROYECTO, validador

from electricos.calc.motor import calcular
from electricos.modelo import Circuito, Condiciones, Servicio, Tablero

CASOS = cargar()
por_id = pytest.mark.parametrize("caso", CASOS, ids=[c["id"] for c in CASOS])


@por_id
def test_resultado_aprobado(caso):
    if caso["aprobacion"]["estado"] != "aprobado":
        pytest.skip("pendiente de aprobación de un ingeniero")
    e = caso["entrada"]
    r, _ = calcular(leer(Servicio, e["servicio"]), leer(Condiciones, e["condiciones"]),
                    [leer(Tablero, x) for x in e["tableros"]], [leer(Circuito, x) for x in e["circuitos"]])
    obtenido = {tipo: {id_: {k: v and v["valor"] for k, v in x.items()} for id_, x in lista.items()} for tipo, lista in r.model_dump().items()}
    comparar(obtenido, caso["esperado"])


def leer(modelo, datos):
    return modelo.desde_json(json.dumps(datos))


@por_id
def test_caso_bien_formado(caso):
    assert errores(caso) == []
    entrada, esperado = caso["entrada"], caso["esperado"]
    validador("Servicio").validate(entrada["servicio"])
    validador("Condiciones").validate(entrada["condiciones"])
    for tipo in ("tablero", "circuito"):
        for x in entrada[f"{tipo}s"]:
            validador(tipo.capitalize()).validate(x)
        campos = PROYECTO["$defs"][f"Resultados{tipo.capitalize()}"]["properties"]
        for id_, valores in esperado.get(f"{tipo}s", {}).items():
            assert id_ in {x["id"] for x in entrada[f"{tipo}s"]}
            assert set(valores) <= set(campos)


def test_ids_unicos():
    assert len({c["id"] for c in CASOS}) == len(CASOS)


def test_no_se_aprueba_un_caso_incompleto():
    caso = copy.deepcopy(CASOS[0])
    caso["aprobacion"]["estado"] = "aprobado"
    encontrados = errores(caso)
    assert "falta aprobacion.ingeniero" in encontrados
    assert "sin valor: esperado.tableros.T1.interruptor_a" in encontrados
    assert "sin confirmar: entrada.condiciones.material_conductor" in encontrados
    assert "sin confirmar: entrada.circuitos[0].carga_w" in encontrados


def test_un_caso_completo_se_puede_aprobar():
    def completar(x):
        if isinstance(x, list):
            return [completar(v) for v in x]
        if not isinstance(x, dict):
            return x
        if "origen" in x and "estado" in x:
            return {**x, "valor": 1 if x["valor"] is None else x["valor"], "estado": "confirmado"}
        return {k: completar(v) for k, v in x.items()}

    def llenar(x):
        return {k: llenar(v) for k, v in x.items()} if isinstance(x, dict) else 1

    caso = CASOS[0]
    aprobado = {"entrada": completar(caso["entrada"]), "esperado": llenar(caso["esperado"]),
                "aprobacion": {"estado": "aprobado", "ingeniero": "ing-1", "fecha": "2026-01-01", "norma": "N"}}
    assert errores(aprobado) == []


def test_comparar_detecta_diferencias():
    esperado = {"T1": {"corriente_a": 100.0, "calibre_fase": "x"}}
    comparar({"T1": {"corriente_a": 100.4, "calibre_fase": "x"}}, esperado)
    for malo in ({"corriente_a": 101.0, "calibre_fase": "x"}, {"corriente_a": 100.0, "calibre_fase": "y"}, {}):
        with pytest.raises(AssertionError):
            comparar({"T1": malo}, esperado)
