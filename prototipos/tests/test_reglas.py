import pytest

from electricos_proto.reglas import REGLAS, REVISAR, aprobada, evaluar

APROBADA = {"estado": "aprobada", "norma": "N", "aprobada_por": "Ing.", "fecha": "2026-01-01"}


@pytest.mark.parametrize("regla", ["gfci", "afci", "supresor_sobretensiones"])
@pytest.mark.parametrize("lugar", ["baño", "cocina", "cochera", "exterior", "dormitorio", "tablero", None])
def test_revisar_mientras_no_este_aprobada(regla, lugar):
    # Un evaluador que ya exista no puede saltarse la aprobación.
    pendiente = {regla: {**APROBADA, "estado": "pendiente"}}
    assert evaluar(regla, {"lugar": lugar}, pendiente, {regla: lambda d: "no"}) == REVISAR


@pytest.mark.parametrize("regla", ["gfci", "afci", "supresor_sobretensiones"])
def test_registro_del_proyecto(regla):
    if aprobada(REGLAS[regla]):
        pytest.skip("regla ya aprobada")
    assert evaluar(regla, {}) == REVISAR


@pytest.mark.parametrize("falta", ["norma", "aprobada_por", "fecha"])
def test_aprobacion_incompleta_es_revisar(falta):
    assert evaluar("r", {}, {"r": {**APROBADA, falta: None}}, {"r": lambda d: "no"}) == REVISAR


def test_aprobada_sin_evaluador_es_revisar():
    assert evaluar("r", {}, {"r": APROBADA}, {}) == REVISAR


def test_aprobada_y_completa_usa_el_evaluador():
    assert evaluar("r", {}, {"r": APROBADA}, {"r": lambda d: "requerido"}) == "requerido"


def test_regla_desconocida_es_error():
    with pytest.raises(KeyError):
        evaluar("no_existe", {})
