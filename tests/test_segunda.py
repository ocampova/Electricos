"""La segunda mirada a los cuartos: corrige dentro de la lectura, no recibe textos del plano y no toca lo que está escrito en él."""
import base64
import io
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image
from psycopg import conninfo
from shapely import Polygon
from sinteticos import casa_con_vestibulo
from test_recintos import cambios, procesar
from test_servidor import anonimo, cfg, crear, subir, web  # noqa: F401

from electricos.config import Config
from electricos.extract.extraccion import reconocer
from electricos.extract.retrato import retratar
from electricos.flujo import base, segunda
from electricos.modelo import Dato

PRIVADO = "FAMILIA INVENTADA"


def plano(**mas):
    doc = casa_con_vestibulo(**{"capa": "MUROS", "largo": 3.4, **mas})  # con un pasillo que nadie nombró
    doc.modelspace().add_text(PRIVADO, height=0.3).set_placement((5, 3))
    return doc


@pytest.fixture(scope="module")
def e():
    return reconocer(plano(), "arq")


@pytest.fixture(scope="module")
def p(e):
    return segunda._proyecto({"archivo_id": "arq", "formato": "dxf", "sha256": "0" * 64}, e)


def numero(p, tipo):
    return next(i for i, r in segunda.numerados(p, p.niveles[0].id).items() if r.tipo.valor == tipo)


def obs(accion, cuarto, seguridad="alta", **k):
    return segunda.Observacion(accion=accion, cuarto=cuarto, seguridad=seguridad, **k)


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


def test_corrige_los_cuartos(e, p):
    nivel, pasillo, sala = p.niveles[0].id, numero(p, None), numero(p, "sala-comedor")
    id_, id_sala = (segunda.numerados(p, nivel)[i].id for i in (pasillo, sala))

    n = segunda.corregir(e, p, nivel, [obs("nombrar", pasillo, tipo="pasillo")])
    r = next(x for x in n.recintos if x.id == id_)
    assert (r.tipo.valor, r.tipo.estado, r.tipo.origen, r.exterior.valor) == ("pasillo", "propuesto", segunda.ORIGEN, False)
    assert [x for x in n.recintos if x.id != id_] == [x for x in e.recintos if x.id != id_] and n.aberturas == e.aberturas

    u = segunda.corregir(e, p, nivel, [obs("unir", pasillo, con=sala, tipo="dormitorio")])
    antes, junto = (next(x for x in k.recintos if x.id == id_sala) for k in (e, u))
    assert len(u.recintos) == len(e.recintos) - 1 and junto.tipo == antes.tipo, "manda el nombre escrito en el plano"
    assert Polygon(junto.poligono).area > Polygon(antes.poligono).area + 3
    assert not any(a.tipo == "vano" for a in u.aberturas), "el paso entre los dos ya no existe"
    assert sum(id_sala in a.recintos for a in u.aberturas if a.tipo == "puerta") == 4 and all(id_ not in a.recintos for a in u.aberturas)


def test_no_toca_lo_escrito_ni_lo_imposible(e, p):
    nivel, pasillo, sala, bano = p.niveles[0].id, numero(p, None), numero(p, "sala-comedor"), numero(p, "bano")
    for o in (obs("nombrar", bano, tipo="bodega"), obs("quitar", bano), obs("unir", bano, con=sala), obs("nombrar", pasillo, tipo="nave"),
              obs("nombrar", 99, tipo="sala"), obs("unir", pasillo), obs("unir", pasillo, con=pasillo), obs("nombrar", pasillo, "baja", tipo="pasillo"),
              obs("quitar", pasillo)):  # tiene puertas: es un cuarto
        assert segunda.corregir(e, p, nivel, [o]) == e, o


def test_quita_lo_que_no_es_un_cuarto_y_no_une_los_lejanos(e):
    suelto = e.recintos[0].model_copy(update={"id": "tabla", "poligono": [(40, 0), (45, 0), (45, 5), (40, 5)],
                                              "tipo": Dato[str](valor=None, estado="revisar", origen="sin nombre")})
    con = e.model_copy(update={"recintos": [*e.recintos, suelto]})
    p = segunda._proyecto({"archivo_id": "arq", "formato": "dxf", "sha256": "0" * 64}, con)
    k, nivel = len(con.recintos), p.niveles[0].id
    assert segunda.corregir(con, p, nivel, [obs("unir", k, con=numero(p, "sala-comedor"))]) == con
    assert segunda.corregir(con, p, nivel, [obs("quitar", k), obs("nombrar", k, tipo="bodega")]) == e


def test_entiende_la_respuesta():
    bueno = '{"observaciones": [{"accion": "quitar", "cuarto": 1, "seguridad": "alta"}, {"accion": "volar"}, 3]}'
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


def datos(doc):
    doc.write(t := io.StringIO())
    return t.getvalue().encode()


def el_pasillo(accion, **k):
    """Contesta sobre el cuarto sin nombre, buscándolo en lo que recibió."""
    def contesta(cuerpo):
        cuartos = json.loads(cuerpo["messages"][1]["content"][0]["text"].split("\n", 1)[1])["cuartos"]
        n = {c["tipo"]: c["cuarto"] for c in cuartos}
        return {"observaciones": [{"accion": accion, "cuarto": n["sin nombre"], "seguridad": "alta", **{a: n.get(b, b) for a, b in k.items()}}]}
    return contesta


def leer(web, trabajador, doc):  # noqa: F811
    id_ = crear(web)
    a = subir(web, id_, datos(doc)).json()["id"]
    procesar(trabajador)
    return id_, a, web.get(f"/api/proyectos/{id_}/recintos").json()


def test_los_cuartos_llegan_ya_corregidos(web, trabajador, hermes):  # noqa: F811
    hermes["respuesta"] = el_pasillo("nombrar", tipo="pasillo")
    id_, a, r = leer(web, trabajador, plano())
    assert r["numero"] == 1 and [x["codigo"] for x in r["pendientes"]] == ["escala_sin_confirmar"] and "pasillo" in [x["tipo"]["valor"] for x in r["recintos"]]

    [cuerpo] = hermes["recibido"]
    imagen = cuerpo["messages"][1]["content"][1]["image_url"]["url"]
    assert base64.b64decode(imagen.split(",")[1]).startswith(b"\x89PNG")
    for privado in (PRIVADO, "Ana", id_, a, ".dxf", *(n["nombre"] for n in r["niveles"])):
        assert privado not in json.dumps(cuerpo["messages"], ensure_ascii=False), privado

    # Leer otra vez vuelve a mirar, y la persona puede corregir y aprobar como siempre.
    hermes["respuesta"] = el_pasillo("unir", con="sala-comedor")
    web.post(f"/api/archivos/{a}/reconocimiento", json={"metros_por_unidad": None})
    procesar(trabajador)
    otra = web.get(f"/api/proyectos/{id_}/recintos").json()
    assert len(otra["recintos"]) == len(r["recintos"]) - 1
    assert web.put(f"/api/proyectos/{id_}/recintos", json=cambios(otra)).status_code == 200


@pytest.mark.parametrize("respuesta", [None, "No sé", {"observaciones": [{"accion": "nombrar", "cuarto": 99, "tipo": "sala", "seguridad": "alta"}]}])
def test_si_no_ayuda_quedan_los_cuartos_del_programa(web, trabajador, hermes, respuesta):  # noqa: F811
    hermes["respuesta"] = respuesta
    *_, r = leer(web, trabajador, plano())
    assert len(hermes["recibido"]) == 1 and len(r["recintos"]) == 5 and [x["tipo"]["valor"] for x in r["recintos"]].count(None) == 1


def test_cuando_no_se_envia_nada(web, trabajador, cfg, hermes, monkeypatch):  # noqa: F811
    leer(web, trabajador, plano(largo=1.45))  # sin dudas
    leer(web, cfg, plano())  # sin asistente
    monkeypatch.setattr(segunda, "POR_DIA", 1)
    *_, r = leer(web, trabajador, plano())  # pasado el límite del día
    assert hermes["recibido"] == [] and len(r["recintos"]) == 5
