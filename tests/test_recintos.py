"""Del plano subido a los recintos aprobados por una persona."""
import io

import ezdxf
import psycopg
import pytest
import sinteticos
from conftest import PLANTAS, generar_planta
from psycopg import conninfo
from test_servidor import CLAVE, anonimo, cfg, crear, filas, subir, web  # noqa: F401

from electricos.flujo import base, revisiones, trabajos
from electricos.modelo import Proyecto


@pytest.fixture(scope="session")
def planta_dxf(tmp_path_factory):
    """Una sola planta: el reconocimiento de las demás se prueba en test_extraccion."""
    return generar_planta(PLANTAS[0], tmp_path_factory.mktemp("plantas"))


def procesar(cfg):
    while trabajos.procesar_uno(cfg):
        pass


def cambios(r, **otros):
    return {"base": r["numero"], "niveles": [{"id": n["id"], "nombre": n["nombre"], "escala_confirmada": True} for n in r["niveles"]],
            "recintos": [{"id": x["id"], "nivel_id": x["nivel_id"], "tipo": x["tipo"]["valor"], "exterior": x["exterior"]["valor"],
                          "poligono": x["poligono"]} for x in r["recintos"]],
            "aberturas": [{k: x[k] for k in ("id", "nivel_id", "tipo", "extremos")} for x in r["aberturas"]], **otros}


@pytest.fixture
def leido(web, cfg, planta_dxf):  # noqa: F811
    p = crear(web)
    a = subir(web, p, planta_dxf[1].read_bytes()).json()["id"]
    procesar(cfg)
    return p, a, web.get(f"/api/proyectos/{p}/recintos").json()


def aprobar(web, p, sha, clave=CLAVE):  # noqa: F811
    return web.post(f"/api/proyectos/{p}/aprobaciones", json={"sha256": sha, "clave": clave})


def test_de_la_subida_a_la_aprobacion(web, cfg, leido):  # noqa: F811
    p, a, r = leido
    ruta = f"/api/proyectos/{p}/recintos"
    [ficha] = web.get(f"/api/proyectos/{p}").json()["archivos"]
    assert (ficha["estado"], ficha["reconocimiento"]) == ("listo", "listo")
    assert r["numero"] == 1 and r["autor"] is None and r["aprobacion"] is None
    assert [x["codigo"] for x in r["pendientes"]] == ["escala_sin_confirmar"]
    assert aprobar(web, p, r["sha256"]).status_code == 400, "con pendientes no se aprueba"
    assert web.get(f"/api/archivos/{a}/control").status_code == 404

    c = cambios(r)
    corregido = c["recintos"][0]
    antes = corregido["tipo"]
    corregido["tipo"] = "bodega"
    assert web.put(ruta, json=c).json() == {"numero": 2}
    r2 = web.get(ruta).json()
    assert r2["autor"] == "Ana Prueba" and r2["pendientes"] == []
    assert r2["recintos"][0]["tipo"] == {"valor": "bodega", "estado": "confirmado", "origen": "persona", "confianza": None}
    assert r2["recintos"][1] == r["recintos"][1], "lo que no se tocó conserva su procedencia"
    assert web.put(ruta, json=cambios(r2)).json() == {"numero": 2}, "sin cambios no hay revisión nueva"

    assert aprobar(web, p, r2["sha256"], "otra clave larga").status_code == 400
    assert aprobar(web, p, r["sha256"]).status_code == 409, "solo se aprueba lo último"
    assert aprobar(web, p, r2["sha256"]).status_code == 201
    assert aprobar(web, p, r2["sha256"]).status_code == 409, "ya hay otra revisión: la instalación se propuso sola"
    assert aprobar(web, p, web.get(ruta).json()["sha256"]).status_code == 400, "ya están aprobados"
    aprobada = web.get(ruta).json()["aprobacion"]
    n = len(r["recintos"])
    assert aprobada["nombre"] == "Ana Prueba"
    assert aprobada["acierto"] == {"recintos": n, "con_forma": n, "con_tipo": n - 1, "de_mas": 0}
    assert web.get(f"/api/proyectos/{p}").json()["recintos"]["aprobacion"]

    procesar(cfg)
    control = web.get(f"/api/archivos/{a}/control")
    assert control.status_code == 200 and "control%20rev%202.dxf" in control.headers["content-disposition"]
    textos = {t.dxf.text for t in ezdxf.read(io.StringIO(control.text)).modelspace().query("TEXT[layer=='E-CTRL-RECINTOS']")}
    assert any(t.startswith("BODEGA") for t in textos)

    # Un cambio posterior deja sin efecto la aprobación; volver a lo aprobado la recupera.
    c = cambios(web.get(ruta).json())
    c["recintos"][0]["tipo"] = antes
    assert web.put(ruta, json=c).json() == {"numero": 4}
    assert web.get(ruta).json()["aprobacion"] is None
    assert [f["accion"] for f in filas(cfg, "SELECT accion FROM auditoria ORDER BY id")][-4:] == [
        "revision_guardada", "recintos_aprobados", "diseno_propuesto", "revision_guardada"]


def test_dos_personas_a_la_vez(web, leido):  # noqa: F811
    p, _, r = leido
    ruta = f"/api/proyectos/{p}/recintos"
    assert web.put(ruta, json=cambios(r)).status_code == 200
    assert web.put(ruta, json=cambios(r)).status_code == 409


def test_cambios_que_no_se_aceptan(web, leido):  # noqa: F811
    p, _, r = leido
    ruta, nivel = f"/api/proyectos/{p}/recintos", r["niveles"][0]["id"]

    def con_recinto(**k):
        nuevo = {"id": "x1", "nivel_id": nivel, "tipo": "sala", "exterior": False, "poligono": [[0, 0], [3, 0], [3, 3], [0, 3]], **k}
        return cambios(r, recintos=[nuevo])
    for malo in (con_recinto(poligono=[[0, 0], [3, 3], [3, 0], [0, 3]]), con_recinto(poligono=[[0, 0], [1, 0], [2, 0]]),
                 con_recinto(tipo="nave espacial"), con_recinto(nivel_id="otro"), cambios(r, base=0), cambios(r, niveles=[]),
                 con_recinto(poligono=[[0, 0], [3, 0]]), con_recinto(extra=1),
                 cambios(r, aberturas=[{"id": "a", "nivel_id": nivel, "tipo": "puerta", "extremos": [[0, 0], [0, 0]]}])):
        assert web.put(ruta, json=malo).status_code in (400, 422), malo
    repetido = con_recinto()
    repetido["recintos"] *= 2
    assert web.put(ruta, json=repetido).status_code in (400, 422)
    assert web.put(ruta, content=b'{"base": NaN}', headers={"content-type": "application/json"}).status_code == 422
    assert web.get(ruta).json()["numero"] == 1


def test_pendientes(web, leido):  # noqa: F811
    p, _, r = leido
    ruta = f"/api/proyectos/{p}/recintos"
    c = cambios(r)
    c["recintos"][0]["tipo"] = None
    c["recintos"].append({**c["recintos"][1], "id": "encima"})
    c["aberturas"] = []
    web.put(ruta, json=c)
    r2 = web.get(ruta).json()
    assert {x["codigo"] for x in r2["pendientes"]} == {"sin_tipo", "se_traslapan"}
    assert aprobar(web, p, r2["sha256"]).status_code == 400
    # Quitar el nivel completo no deja nada por aprobar.
    c = cambios(r2, recintos=[])
    web.put(ruta, json=c)
    assert [x["codigo"] for x in web.get(ruta).json()["pendientes"]] == ["sin_recintos"]


def test_escala_indicada_por_una_persona(web, cfg, planta_dxf, tmp_path):  # noqa: F811
    doc = sinteticos.sin_puertas_ni_unidades(ezdxf.readfile(planta_dxf[1]))
    doc.saveas(tmp_path / "x.dxf")
    p = crear(web)
    a = subir(web, p, (tmp_path / "x.dxf").read_bytes()).json()["id"]
    procesar(cfg)
    r = web.get(f"/api/proyectos/{p}/recintos").json()
    assert r["recintos"] == [] and [x["codigo"] for x in r["pendientes"]] == ["sin_escala"]
    assert web.put(f"/api/proyectos/{p}/recintos", json=cambios(r)).status_code == 400, "no se confirma una escala que falta"
    assert web.post(f"/api/archivos/{a}/reconocimiento", json={"metros_por_unidad": 0}).status_code == 422
    assert web.post(f"/api/archivos/{a}/reconocimiento", json={"metros_por_unidad": 1.0}).status_code == 202
    assert web.post(f"/api/archivos/{a}/reconocimiento", json={}).status_code == 409
    procesar(cfg)
    r = web.get(f"/api/proyectos/{p}/recintos").json()
    assert r["numero"] == 2 and r["recintos"] and r["niveles"][0]["metros_por_unidad"]["estado"] == "confirmado"


def test_repetir_el_analisis_conserva_las_correcciones(web, cfg, leido):  # noqa: F811
    p, a, r = leido
    web.put(f"/api/proyectos/{p}/recintos", json=cambios(r))
    web.post(f"/api/archivos/{a}/diagnostico")
    procesar(cfg)
    assert web.get(f"/api/proyectos/{p}/recintos").json()["numero"] == 2


def test_dos_archivos_son_dos_niveles(web, cfg, leido, planta_dxf):  # noqa: F811
    p, a, r = leido
    subir(web, p, planta_dxf[1].read_bytes() + b"\n", "alta.dxf")
    procesar(cfg)
    r2 = web.get(f"/api/proyectos/{p}/recintos").json()
    assert [n["nombre"] for n in r2["niveles"]] == ["Planta 1", "Planta 2"]
    assert len(r2["recintos"]) == 2 * len(r["recintos"])
    web.post(f"/api/archivos/{a}/reconocimiento", json={})
    procesar(cfg)
    assert len(web.get(f"/api/proyectos/{p}/recintos").json()["recintos"]) == 2 * len(r["recintos"])


def test_casa_repetida_en_el_archivo(web, cfg, planta_dxf, tmp_path):  # noqa: F811
    """Se usa una copia y se dice; quien sabe que son dos casas puede pedir todas."""
    doble = tmp_path / "doble.dxf"
    sinteticos.dos_plantas(ezdxf.readfile(planta_dxf[1])).saveas(doble)
    p = crear(web)
    a = subir(web, p, doble.read_bytes(), "doble.dxf").json()["id"]
    procesar(cfg)
    r = web.get(f"/api/proyectos/{p}/recintos").json()
    assert len(r["niveles"]) == 1 and [x["codigo"] for x in r["avisos"]].count("casa_repetida") == 1
    assert web.post(f"/api/archivos/{a}/reconocimiento", json={"todas": True}).status_code == 202
    procesar(cfg)
    r2 = web.get(f"/api/proyectos/{p}/recintos").json()
    assert len(r2["niveles"]) == 2 and len(r2["recintos"]) == 2 * len(r["recintos"])
    assert "casa_repetida" not in [x["codigo"] for x in r2["avisos"]]


def test_reservado_y_electrico_no_se_reconocen(web, cfg, planta_dxf):  # noqa: F811
    datos = planta_dxf[1].read_bytes()
    reservado = crear(web, "reservado")
    a = subir(web, reservado, datos).json()["id"]
    assert web.post(f"/api/archivos/{a}/reconocimiento", json={}).status_code == 409

    def electrico(p):
        return web.post(f"/api/proyectos/{p}/archivos", data={"rol": "electrico_historico"}, files={"archivo": ("e.dxf", datos)})
    assert electrico(crear(web)).status_code == 400, "un proyecto nuevo no lleva eléctrico"
    historico = crear(web, "patrones")
    assert electrico(historico).status_code == 201
    procesar(cfg)
    assert web.get(f"/api/proyectos/{historico}/recintos").status_code == 404
    assert {f["tipo"] for f in filas(cfg, "SELECT tipo FROM trabajos")} == {"diagnosticar", "leer"}


def test_revisiones_y_aprobaciones_inmutables(web, cfg, leido):  # noqa: F811
    for orden in ("UPDATE revisiones SET numero = 9", "DELETE FROM revisiones", "TRUNCATE aprobaciones",
                  "INSERT INTO revisiones (proyecto_id, numero, contenido, sha256, creada_por) "
                  "SELECT proyecto_id, 2, '{}', sha256, (SELECT id FROM usuarios) FROM revisiones"):
        with pytest.raises(psycopg.Error), base.conectar(cfg.base_datos) as con:
            con.execute(orden)
    [f] = filas(cfg, "SELECT contenido FROM revisiones")
    p = Proyecto.desde_json(f["contenido"])
    assert "planta.dxf" not in f["contenido"] and "Ana" not in f["contenido"], "sin nombres de archivos ni de personas"
    assert revisiones.huella(p) == revisiones.huella(p.model_copy(update={"revision": 8}))


def test_archivos_analizados_antes_se_ponen_al_dia(web, cfg, leido):  # noqa: F811
    p, a, _ = leido
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE diagnosticos SET resultado = resultado - 'origen'")
        trabajos.completar(con)
        trabajos.completar(con)
    assert len(filas(cfg, "SELECT 1 FROM trabajos WHERE estado = 'pendiente'")) == 1
    procesar(cfg)
    assert web.get(f"/api/archivos/{a}/diagnostico").json()["origen"]
    with base.conectar(cfg.base_datos) as con:
        trabajos.completar(con)
    assert trabajos.procesar_uno(cfg) is False


def test_el_worker_no_puede_aprobar_ni_ver_cuentas(web, cfg, planta_dxf):  # noqa: F811
    """Todo el trabajo se hace con el rol limitado de la base de datos."""
    clave = "k" * 30
    base.dar_clave(cfg.base_datos, "electricos_worker", clave)
    with pytest.raises(SystemExit):
        base.dar_clave(cfg.base_datos, "electricos_worker", "corta")
    limitado = cfg.__class__(**{**cfg.__dict__, "base_datos": conninfo.make_conninfo(
        cfg.base_datos, user="electricos_worker", password=clave)})
    p = crear(web)
    a = subir(web, p, planta_dxf[1].read_bytes()).json()["id"]
    with base.conectar(limitado.base_datos) as con:
        trabajos.completar(con)
    procesar(limitado)
    r = web.get(f"/api/proyectos/{p}/recintos").json()
    web.put(f"/api/proyectos/{p}/recintos", json=cambios(r))
    assert aprobar(web, p, web.get(f"/api/proyectos/{p}/recintos").json()["sha256"]).status_code == 201
    procesar(limitado)
    assert web.get(f"/api/archivos/{a}/control").status_code == 200
    for orden in ("SELECT * FROM usuarios", "SELECT * FROM sesiones", "SELECT * FROM aprobaciones", "SELECT nombre FROM proyectos",
                  "INSERT INTO aprobaciones DEFAULT VALUES", "UPDATE proyectos SET uso = 'operacion'",
                  "DELETE FROM archivos", "UPDATE revisiones SET numero = 1", "INSERT INTO auditoria (accion) VALUES ('x')"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), base.conectar(limitado.base_datos) as con:
            con.execute(orden)


def test_solo_aprueba_quien_administra(web, cfg, leido):  # noqa: F811
    p, _, r = leido
    web.put(f"/api/proyectos/{p}/recintos", json=cambios(r))
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE miembros SET rol = 'miembro'")
    assert aprobar(web, p, web.get(f"/api/proyectos/{p}/recintos").json()["sha256"]).status_code == 403


def test_unir_y_dividir_por_web(web, leido):  # noqa: F811
    p, _, _ = leido
    ruta = f"/api/proyectos/{p}/recintos/formas"
    a, b = [[0, 0], [3, 0], [3, 3], [0, 3]], [[3.1, 0], [6, 0], [6, 3], [3.1, 3]]
    assert len(web.post(ruta, json={"poligonos": [a, b]}).json()) == 1
    assert len(web.post(ruta, json={"poligonos": [a], "corte": [[1, 0], [1, 3]]}).json()) == 2
    assert "de lado a lado" in web.post(ruta, json={"poligonos": [a], "corte": [[9, 0], [9, 3]]}).json()["detail"]
