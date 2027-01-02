"""La mirada del asistente a los planos de ejemplo: reconoce lo que falta, no pregunta y nunca estropea lo leído."""
import json

import pytest
from test_conocimiento import electrico, equipo, otra_oficina  # noqa: F401
from test_diseno import casa  # noqa: F401
from test_recintos import planta_dxf, procesar  # noqa: F401
from test_segunda import hermes, trabajador  # noqa: F401
from test_servidor import anonimo, cfg, web  # noqa: F401

from electricos.diseno.historico import _copias
from electricos.extract.electrico import leer_archivo
from electricos.flujo import base, conocimiento, ejemplos, segunda

FRASE = "En los dormitorios, un tomacorriente a cada lado de la cama"


def responde(tipo="toma-alta", seguridad="alta"):
    def contesta(cuerpo):
        if cuerpo["messages"][0]["content"] == segunda.INSTRUCCIONES:
            return {"observaciones": []}
        return {"simbolos": [{"id": "X1", "tipo": tipo, "seguridad": seguridad}, {"id": "X9", "tipo": "luz", "seguridad": "alta"}, {"id": 3}],
                "costumbres": [FRASE, FRASE, 7, "x" * 500]}
    return contesta


@pytest.fixture
def subido(web, equipo, electrico, tmp_path):  # noqa: F811
    ruta = f"/api/equipos/{equipo}/conocimiento"
    datos = otra_oficina(electrico[0], tmp_path / "o.dxf").read_bytes()
    assert web.post(f"{ruta}/archivos", files={"archivo": ("Casa de Ana Privada.dxf", datos)}).status_code == 201
    return ruta


def test_reconoce_el_simbolo_y_no_lo_pregunta(web, cfg, trabajador, hermes, subido, equipo):  # noqa: F811
    hermes["respuesta"] = responde()
    procesar(trabajador)
    v = web.get(subido).json()
    assert v["desconocidos"] == [] and [(x["clave"], x["tipo"]) for x in v["vistos"]] == [("zeta", "toma-alta")]
    enviado = json.dumps(hermes["recibido"], ensure_ascii=False)
    for privado in ("Privada", "zeta", "BLOQUE12", "TOMACORRIENTE DOBLE CON", "S.N.P.T"):
        assert privado not in enviado, privado

    # Una persona puede corregirlo y su palabra manda.
    assert web.put(f"{subido}/simbolos", json={"clave": "zeta", "tipo": "luz"}).status_code == 200
    v = web.get(subido).json()
    assert v["vistos"] == [] and v["dichos"] == [{"clave": "zeta", "tipo": "luz"}]
    with base.conectar(cfg.base_datos) as con:
        assert conocimiento.costumbres(con, equipo) == [[FRASE]]


@pytest.mark.parametrize("seguridad,tipo", [("baja", "toma-alta"), ("alta", "nave")])
def test_lo_que_no_sabe_queda_sin_tipo_y_sin_preguntar(web, trabajador, hermes, subido, seguridad, tipo):  # noqa: F811
    hermes["respuesta"] = responde(tipo, seguridad)
    procesar(trabajador)
    v = web.get(subido).json()
    assert v["desconocidos"] == [] and [x["tipo"] for x in v["vistos"]] == [None]


@pytest.mark.parametrize("respuesta", [None, "no sé", {"observaciones": []}])
def test_si_falla_se_pregunta_como_antes(web, trabajador, hermes, subido, respuesta):  # noqa: F811
    hermes["respuesta"] = respuesta
    procesar(trabajador)
    v = web.get(subido).json()
    assert [x["clave"] for x in v["desconocidos"]] == ["zeta"] and v["vistos"] == [] and v["planos"][0]["motivo"] is None


def test_limite_del_dia(web, trabajador, hermes, subido, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ejemplos, "POR_DIA", 0)
    procesar(trabajador)
    assert hermes["recibido"] == [] and len(web.get(subido).json()["desconocidos"]) == 1


def test_una_planta_repetida_se_mira_una_vez_y_sigue_siendo_la_misma(electrico, tmp_path, monkeypatch):  # noqa: F811
    planta = leer_archivo(otra_oficina(electrico[0], tmp_path / "o.dxf", laminas=True), "a1").planta
    planta = planta.model_copy(update={"recintos": [r.model_copy(update={"tipo": r.tipo.model_copy(update={"valor": None, "estado": "revisar"})}) for r in planta.recintos]})
    assert _copias(planta.niveles, planta.recintos)
    miradas = []

    def mirar(cfg, t, e, original, carpeta, plantas):  # noqa: F811
        miradas.extend(plantas)
        return e.model_copy(update={"recintos": [r for r in e.recintos if r.nivel_id != plantas[0]][:1]})
    monkeypatch.setattr(segunda, "mirar", mirar)
    assert ejemplos.nombrar_cuartos(None, {}, planta, None, None) == planta, "así ya no se reconocería la copia"
    assert len(miradas) == 1
