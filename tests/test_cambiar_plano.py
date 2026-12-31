"""Cambiar un plano por su versión corregida, reiniciar un proyecto y eliminarlo."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from psycopg import conninfo
from test_aprender import aprobar_casa
from test_recintos import aprobar, cambios, planta_dxf, procesar  # noqa: F401
from test_servidor import CLAVE, anonimo, cfg, crear, filas, subir, web  # noqa: F401

from electricos.api.app import crear_app
from electricos.flujo import base, equipos, usuarios


@pytest.fixture
def worker(cfg):  # noqa: F811
    """Con su rol limitado: así se ve si le falta un permiso."""
    base.dar_clave(cfg.base_datos, "electricos_worker", "k" * 30)
    return replace(cfg, base_datos=conninfo.make_conninfo(cfg.base_datos, user="electricos_worker", password="k" * 30))


@pytest.fixture
def plano(planta_dxf):  # noqa: F811
    return planta_dxf[1].read_bytes()


def corregido(plano, n=1):
    return b"999\ncorregido %d\n" % n + plano


def cambiar(web, archivo, datos):  # noqa: F811
    return web.post(f"/api/archivos/{archivo}/cambio/archivos", files={"archivo": ("nuevo.dxf", datos)})


def ver(web, p):  # noqa: F811
    return web.get(f"/api/proyectos/{p}").json()


def lista(web, eliminados=False):  # noqa: F811
    equipo = web.get("/api/yo").json()["equipos"][0]["id"]
    return [x["id"] for x in web.get(f"/api/proyectos?equipo={equipo}&eliminados={eliminados}").json()]


def test_el_corregido_toma_el_lugar_del_anterior(web, worker, plano):  # noqa: F811
    p = aprobar_casa(web, worker, plano, entregar=False)
    [antes] = ver(web, p)["archivos"]
    assert cambiar(web, antes["id"], plano).status_code == 409, "es el mismo archivo"
    assert ver(web, p)["archivos"][0]["id"] == antes["id"] and ver(web, p)["diseno"]["aprobacion"]
    nuevo = cambiar(web, antes["id"], corregido(plano))
    assert nuevo.status_code == 201, nuevo.text
    v = ver(web, p)
    assert [a["id"] for a in v["archivos"]] == [nuevo.json()["id"]] and v["recintos"] is None and v["diseno"] is None
    assert web.get(f"/api/proyectos/{p}/diseno").status_code == 404
    procesar(worker)
    r = web.get(f"/api/proyectos/{p}/recintos").json()
    assert r["recintos"] and {n["archivo_id"] for n in r["niveles"]} == {nuevo.json()["id"]} and r["aprobacion"] is None
    web.put(f"/api/proyectos/{p}/recintos", json=cambios(r))
    assert aprobar(web, p, web.get(f"/api/proyectos/{p}/recintos").json()["sha256"]).status_code == 201
    assert web.get(f"/api/proyectos/{p}/diseno").json()["dispositivos"], "la instalación se propone sola otra vez"
    assert cambiar(web, antes["id"], corregido(plano, 2)).status_code == 409, "ya se había cambiado"
    assert web.post(f"/api/archivos/{antes['id']}/reconocimiento", json={}).status_code == 409
    assert web.get(f"/api/archivos/{antes['id']}/original").content == plano, "no se borra"


def test_cambiar_uno_conserva_los_otros_planos(web, worker, plano):  # noqa: F811
    p = crear(web)
    a, b = (subir(web, p, x).json()["id"] for x in (plano, corregido(plano)))
    procesar(worker)
    ruta = f"/api/proyectos/{p}/recintos"
    r = web.get(ruta).json()
    c = cambios(r)
    de_b = {n["id"] for n in r["niveles"] if n["archivo_id"] == b}
    x = next(x for x in c["recintos"] if x["nivel_id"] in de_b)
    x["tipo"] = "bodega"
    assert web.put(ruta, json=c).status_code == 200
    nuevo = cambiar(web, a, corregido(plano, 2)).json()["id"]
    r = web.get(ruta).json()
    assert {n["archivo_id"] for n in r["niveles"]} == {b} and next(y for y in r["recintos"] if y["id"] == x["id"])["tipo"]["valor"] == "bodega"
    procesar(worker)
    r = web.get(ruta).json()
    assert {n["archivo_id"] for n in r["niveles"]} == {b, nuevo} and next(y for y in r["recintos"] if y["id"] == x["id"])["tipo"]["valor"] == "bodega"


def test_lo_que_se_estaba_leyendo_no_vuelve(web, worker, plano):  # noqa: F811
    p = crear(web)
    a = subir(web, p, plano).json()["id"]
    nuevo = cambiar(web, a, corregido(plano)).json()["id"]
    procesar(worker)
    assert {n["archivo_id"] for n in web.get(f"/api/proyectos/{p}/recintos").json()["niveles"]} == {nuevo}


def test_reiniciar(web, cfg, worker, plano):  # noqa: F811
    p = aprobar_casa(web, worker, plano, entregar=False)
    req = web.get(f"/api/proyectos/{p}/requisitos").json()
    d = {"base": req["numero"], "condiciones": {k: v["valor"] for k, v in req["condiciones"].items()} | {"temperatura_ambiente_c": 31},
         "corriente_cortocircuito_a": None, "equipos": [], "tipo_vivienda": "casa", "fuera_de_alcance": []}
    r = web.put(f"/api/proyectos/{p}/requisitos", json=d)
    assert r.status_code == 200, r.text
    ubicacion = web.get(f"/api/proyectos/{p}/ubicacion").json()
    ubicacion = {k: v for k, v in ubicacion.items() if k not in ("crtm05", "escala")} | {"propietario": "Persona de Prueba"}
    assert web.put(f"/api/proyectos/{p}/ubicacion", json=ubicacion).status_code == 200
    assert web.post(f"/api/proyectos/{p}/reinicio").status_code == 200
    v = ver(web, p)
    assert v["archivos"] == [] and v["recintos"] is None and v["ubicacion"]["cajetin"]
    n = filas(cfg, "SELECT max(numero) AS n FROM revisiones")[0]["n"]
    assert subir(web, p, plano).status_code == 201, "se puede volver a subir el mismo"
    procesar(worker)
    assert web.get(f"/api/proyectos/{p}/recintos").json()["numero"] == n + 1
    assert web.get(f"/api/proyectos/{p}/requisitos").json()["condiciones"]["temperatura_ambiente_c"]["valor"] == 31
    assert web.post(f"/api/proyectos/{p}/reinicio").status_code == 200 and web.post(f"/api/proyectos/{p}/reinicio").status_code == 200


def test_eliminar_y_recuperar(web, cfg, plano):  # noqa: F811
    p, otro = crear(web), crear(web)
    a = subir(web, p, plano).json()["id"]
    assert web.delete(f"/api/proyectos/{p}").status_code == 200
    assert lista(web) == [otro] and lista(web, True) == [p]
    for ruta in (f"proyectos/{p}", f"proyectos/{p}/recintos", f"archivos/{a}/original"):
        assert web.get(f"/api/{ruta}").status_code == 404
    assert subir(web, p, corregido(plano)).status_code == 404 and web.delete(f"/api/proyectos/{p}").status_code == 404
    with base.conectar(cfg.base_datos) as con:
        equipos.crear(con, "Dos", usuarios.crear(con, "Beto", "Beto Prueba", CLAVE))
    with TestClient(crear_app(cfg)) as beto:
        beto.post("/api/sesion", json={"usuario": "beto", "clave": CLAVE})
        assert beto.post(f"/api/proyectos/{p}/recuperacion").status_code == 404, "es de otro equipo"
        assert beto.delete(f"/api/proyectos/{otro}").status_code == 404 and beto.post(f"/api/proyectos/{otro}/reinicio").status_code == 404
    assert web.post(f"/api/proyectos/{p}/recuperacion").status_code == 200
    assert set(lista(web)) == {p, otro} and lista(web, True) == [] and ver(web, p)["archivos"][0]["id"] == a
    assert web.post(f"/api/proyectos/{p}/recuperacion").status_code == 404


def test_un_proyecto_entregado_no_se_toca(web, cfg, plano):  # noqa: F811
    p = aprobar_casa(web, cfg, plano)
    a = ver(web, p)["archivos"][0]["id"]
    assert [web.delete(f"/api/proyectos/{p}").status_code, web.post(f"/api/proyectos/{p}/reinicio").status_code,
            cambiar(web, a, corregido(plano)).status_code] == [409] * 3
