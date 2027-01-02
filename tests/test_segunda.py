"""La segunda revisión de los cuartos: solo sugiere, no recibe textos del plano y lo que no se puede aplicar no llega a la persona."""
import base64
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from psycopg import conninfo
from shapely import Polygon
from sinteticos import casa_con_vestibulo
from test_recintos import cambios, procesar
from test_servidor import anonimo, cfg, crear, filas, subir, web  # noqa: F401

from electricos.api.app import crear_app
from electricos.config import Config
from electricos.extract.extraccion import reconocer
from electricos.extract.retrato import retratar
from electricos.flujo import base, revisiones, segunda
from electricos.modelo import Archivo, Dato, Proyecto

PRIVADO = "FAMILIA INVENTADA"


def plano(**mas):
    doc = casa_con_vestibulo(**{"capa": "MUROS", "largo": 3.4, **mas})  # con un pasillo que nadie nombró
    doc.modelspace().add_text(PRIVADO, height=0.3).set_placement((5, 3))
    return doc


@pytest.fixture(scope="module")
def p():
    e = reconocer(plano(), "arq")
    campos = revisiones.campos_nuevos("p") | {"archivos": [Archivo(id="arq", rol="arquitectonico", formato="dxf", sha256="0" * 64)]}
    return Proyecto(**campos | {k: getattr(e, k) for k in ("niveles", "recintos", "aberturas", "muebles")})


def numero(p, tipo):
    return next(i for i, r in segunda.numerados(p, p.niveles[0].id).items() if r.tipo.valor == tipo)


def obs(accion, cuarto, seguridad="alta", **k):
    return segunda.Observacion(accion=accion, cuarto=cuarto, motivo="Se ve así en el plano", seguridad=seguridad, **k)


# --- Lo que recibe y lo que se le acepta ---

def test_la_imagen_no_trae_textos(p):
    """Con textos o sin ellos, la imagen es la misma."""
    con, sin = plano(), plano()
    for t in list(sin.modelspace().query("TEXT")):
        sin.modelspace().delete_entity(t)
    a, b = (retratar(d, p, p.niveles[0].id) for d in (con, sin))
    assert a == b and max(Image.open(io.BytesIO(a)).size) == 1400


def test_lo_que_se_le_cuenta(p):
    d = segunda.describir(p, p.niveles[0].id)
    pasillo = next(x for x in d["cuartos"] if x["tipo"] == "sin nombre")
    assert sorted(x["por"] for x in pasillo["se_pasa_a"]) == ["paso sin puerta", "puerta", "puerta", "puerta"]
    assert numero(p, "sala-comedor") in pasillo["junto_a"] and pasillo["mide_m"] == [1.0, 3.4]
    assert PRIVADO not in json.dumps(d) and "pasillo" in d["tipos_permitidos"]


def test_solo_llega_lo_que_se_puede_aplicar(p):
    n, nivel = p.niveles[0].id, lambda *o: segunda.comprobar(p, p.niveles[0].id, list(o))
    pasillo, sala, bano = numero(p, None), numero(p, "sala-comedor"), numero(p, "bano")
    [s] = nivel(obs("nombrar", pasillo, tipo="pasillo"))
    assert (s["accion"], s["tipo"], s["recintos"]) == ("nombrar", "pasillo", [segunda.numerados(p, n)[pasillo].id])
    [s] = nivel(obs("unir", pasillo, con=sala, tipo="dormitorio"))
    assert s["recintos"][0] == segunda.numerados(p, n)[sala].id and s["tipo"] == "sala-comedor", "queda el que tiene nombre en el plano"
    assert nivel(obs("nombrar", bano, tipo="bodega"), obs("quitar", bano), obs("unir", bano, con=sala)) == [], "no contradice lo escrito en el plano"
    assert nivel(obs("nombrar", pasillo, tipo="nave"), obs("nombrar", 99, tipo="sala"), obs("unir", pasillo), obs("unir", pasillo, con=pasillo),
                 obs("nombrar", pasillo, "baja", tipo="pasillo")) == []
    assert [s["accion"] for s in nivel(obs("nombrar", pasillo, tipo="pasillo"), obs("unir", pasillo, con=sala), obs("falta", sala))] == ["unir", "falta"], "una sola por cuarto"


def test_dos_cuartos_lejanos_no_se_unen(p):
    lejos = p.model_copy(update={"recintos": [r.model_copy(update={"tipo": Dato[str](valor=None, estado="revisar", origen="sin nombre")}) for r in p.recintos]})
    a, b = (i for i, r in segunda.numerados(lejos, p.niveles[0].id).items() if p.recintos[i - 1].tipo.valor == "dormitorio")
    assert segunda.comprobar(lejos, p.niveles[0].id, [obs("unir", a, con=b)]) == []


def test_entiende_la_respuesta():
    bueno = '{"observaciones": [{"accion": "falta", "cuarto": 1, "motivo": "Un espacio", "seguridad": "alta"}, {"accion": "volar"}, 3]}'
    assert len(segunda.entender(f"Aquí va:\n```json\n{bueno}\n```")) == 1
    for malo in ("No veo nada", "{roto", '{"otra": 1}'):
        with pytest.raises(ValueError):
            segunda.entender(malo)


# --- De principio a fin ---

@pytest.fixture
def hermes():
    """Un asistente de mentira: contesta lo que diga `respuesta`."""
    estado = {"respuesta": {"observaciones": []}, "recibido": []}

    class Api(BaseHTTPRequestHandler):
        def do_POST(self):
            estado["recibido"].append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            x = estado["respuesta"]
            self.send_response(200 if x is not None else 500)
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": json.dumps(x(estado["recibido"][-1]) if callable(x) else x)}}]}).encode())

        def log_message(self, *_):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    estado["url"] = f"http://127.0.0.1:{s.server_address[1]}"
    yield estado
    s.shutdown()


@pytest.fixture
def trabajador(cfg, hermes):  # noqa: F811
    base.dar_clave(cfg.base_datos, "electricos_worker", "k" * 30)
    return Config(**{**cfg.__dict__, "base_datos": conninfo.make_conninfo(cfg.base_datos, user="electricos_worker", password="k" * 30),
                     "hermes_url": hermes["url"], "hermes_clave": "clave-hermes"})


@pytest.fixture
def con_ia(cfg, hermes, web):  # noqa: F811
    app = crear_app(Config(**{**cfg.__dict__, "hermes_url": hermes["url"], "hermes_clave": "clave-hermes"}))
    with TestClient(app, base_url=str(web.base_url), headers=dict(web.headers), cookies=dict(web.cookies)) as c:
        yield c


def datos(doc):
    doc.write(t := io.StringIO())
    return t.getvalue().encode()


def el_pasillo(accion, **k):
    """Contesta sobre el cuarto sin nombre, buscándolo en lo que recibió."""
    def contesta(cuerpo):
        cuartos = json.loads(cuerpo["messages"][1]["content"][0]["text"].split("\n", 1)[1])["cuartos"]
        n = {c["tipo"]: c["cuarto"] for c in cuartos}
        return {"observaciones": [{"accion": accion, "cuarto": n["sin nombre"], "motivo": "Da a tres puertas", "seguridad": "alta", **{a: n.get(b, b) for a, b in k.items()}}]}
    return contesta


def test_un_plano_con_dudas_se_revisa_solo(con_ia, trabajador, hermes, cfg):  # noqa: F811
    hermes["respuesta"] = el_pasillo("nombrar", tipo="pasillo")
    id_ = crear(con_ia)
    a = subir(con_ia, id_, datos(plano())).json()["id"]
    procesar(trabajador)
    ruta = f"/api/proyectos/{id_}/recintos"
    r = con_ia.get(ruta).json()
    [nivel] = [n["id"] for n in r["niveles"]]
    assert r["segunda"][nivel]["estado"] == "pendiente"
    assert segunda.atender_una(trabajador) and not segunda.atender_una(trabajador)

    [cuerpo] = hermes["recibido"]
    _, imagen = cuerpo["messages"][1]["content"]
    assert base64.b64decode(imagen["image_url"]["url"].split(",")[1]).startswith(b"\x89PNG")
    for privado in (PRIVADO, "Ana", id_, a, ".dxf", *(n["nombre"] for n in r["niveles"])):
        assert privado not in json.dumps(cuerpo["messages"], ensure_ascii=False), privado

    ahora = con_ia.get(ruta).json()
    s = ahora["segunda"][nivel]
    assert s["estado"] == "listo" and [(x["accion"], x["tipo"], x["motivo"]) for x in s["sugerencias"]] == [("nombrar", "pasillo", "Da a tres puertas")]
    assert ahora["numero"] == r["numero"] and ahora["recintos"] == r["recintos"], "sugerir no cambia nada"
    [cuarto] = s["sugerencias"][0]["recintos"]

    # La persona la acepta: se guarda como suya, y la sugerencia ya no hace falta.
    c = cambios(ahora)
    next(x for x in c["recintos"] if x["id"] == cuarto).update(tipo="pasillo", exterior=False)
    assert con_ia.put(ruta, json=c).status_code == 200
    despues = con_ia.get(ruta).json()
    assert next(x for x in despues["recintos"] if x["id"] == cuarto)["tipo"]["origen"] == "persona"
    assert despues["segunda"][nivel]["sugerencias"] == []


def test_pedirla_descartarla_y_leer_otra_vez(con_ia, trabajador, hermes, cfg):  # noqa: F811
    id_ = crear(con_ia)
    a = subir(con_ia, id_, datos(plano())).json()["id"]
    procesar(trabajador)
    segunda.atender_una(trabajador)
    ruta = f"/api/proyectos/{id_}/recintos"
    r = con_ia.get(ruta).json()
    [nivel] = [n["id"] for n in r["niveles"]]
    assert r["segunda"][nivel] == {"id": r["segunda"][nivel]["id"], "estado": "listo", "sugerencias": []}

    hermes["respuesta"] = el_pasillo("unir", con="sala-comedor")
    pedir = {"base": r["numero"], "nivel_id": nivel}
    assert con_ia.post(f"{ruta}/segunda", json={**pedir, "base": 99}).status_code == 409
    assert con_ia.post(f"{ruta}/segunda", json={**pedir, "nivel_id": "otra"}).status_code == 400
    assert con_ia.post(f"{ruta}/segunda", json=pedir).status_code == 202
    segunda.atender_una(trabajador)
    s = con_ia.get(f"{ruta}/segunda").json()[nivel]
    [x] = s["sugerencias"]
    formas = {y["id"]: y["poligono"] for y in r["recintos"]}
    [junto] = con_ia.post(f"{ruta}/formas", json={"poligonos": [formas[i] for i in x["recintos"]]}).json()
    assert Polygon(junto).area > sum(Polygon(formas[i]).area for i in x["recintos"]), "se puede aplicar"
    assert con_ia.post(f"{ruta}/segunda/{s['id']}/descartar", json={"sugerencia": x["id"]}).status_code == 201
    assert con_ia.get(f"{ruta}/segunda").json()[nivel]["sugerencias"] == []

    # Si no contesta, se dice; la pantalla y los cuartos siguen igual.
    hermes["respuesta"] = None
    con_ia.post(f"{ruta}/segunda", json=pedir)
    assert segunda.atender_una(trabajador)
    assert con_ia.get(ruta).json()["segunda"][nivel]["estado"] == "fallido"

    # Buscar los cuartos otra vez empieza otra revisión; lo anterior no cuenta.
    con_ia.post(f"/api/archivos/{a}/reconocimiento", json={"metros_por_unidad": None})
    procesar(trabajador)
    assert con_ia.get(ruta).json()["segunda"][nivel]["estado"] == "pendiente"


def test_sin_dudas_no_se_envia_nada(con_ia, trabajador, hermes, cfg):  # noqa: F811
    id_ = crear(con_ia)
    subir(con_ia, id_, datos(plano(largo=1.45)))
    procesar(trabajador)
    assert not segunda.atender_una(trabajador) and hermes["recibido"] == [] and con_ia.get(f"/api/proyectos/{id_}/recintos").json()["segunda"] == {}


def test_limite_y_sin_asistente(web, con_ia, trabajador, cfg, monkeypatch):  # noqa: F811
    id_ = crear(web)
    subir(web, id_, datos(plano()))
    procesar(cfg)
    ruta = f"/api/proyectos/{id_}/recintos"
    r = web.get(ruta).json()
    pedir = {"base": r["numero"], "nivel_id": r["niveles"][0]["id"]}
    assert r["segunda"] is None and web.post(f"{ruta}/segunda", json=pedir).status_code == 404
    assert filas(cfg, "SELECT id FROM segundas") == []
    monkeypatch.setattr(segunda, "POR_DIA", 1)
    assert con_ia.post(f"{ruta}/segunda", json=pedir).status_code == 202
    assert con_ia.post(f"{ruta}/segunda", json=pedir).status_code == 400
