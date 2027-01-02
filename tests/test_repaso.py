"""El repaso de la instalación: el asistente corrige la propuesta antes de que alguien la vea, y nunca la deja peor."""
import json

import pytest
from test_asistente import mcp, trabajador  # noqa: F401
from test_diseno import envio
from test_recintos import aprobar, cambios, leido, planta_dxf, procesar  # noqa: F401
from test_servidor import CLAVE, anonimo, cfg, web  # noqa: F401

from electricos.api.app import crear_app
from electricos.config import Config
from electricos.flujo import base, conocimiento, pedidos, repaso


@pytest.fixture
def hermes(mcp):  # noqa: F811
    """Como el de los pedidos, pero recibe el mensaje en partes: texto e imágenes."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from test_asistente import con_herramientas
    estado = {"guion": lambda llamar: "Todo bien", "recibido": []}

    class Api(BaseHTTPRequestHandler):
        def do_POST(self):
            cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            estado["recibido"].append(cuerpo)
            contenido = cuerpo["messages"][1]["content"]
            pedido = (contenido if isinstance(contenido, str) else contenido[0]["text"]).split("\n")[0].split(": ")[1]
            texto = estado["guion"](lambda n, **k: json.loads(con_herramientas(mcp[0], (n, {"pedido": pedido, **k}))[1][0].content[0].text))
            self.send_response(200 if texto else 500)
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": texto}}]}).encode())

        def log_message(self, *_):
            pass
    s = ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    estado["url"] = f"http://127.0.0.1:{s.server_address[1]}"
    yield estado
    s.shutdown()


@pytest.fixture
def casa_nueva(cfg, hermes, web, leido):  # noqa: F811
    """Una web con asistente y una casa con los cuartos recién aprobados."""
    from fastapi.testclient import TestClient
    app = crear_app(Config(**{**cfg.__dict__, "hermes_url": hermes["url"], "hermes_clave": "clave-hermes"}))
    p = leido[0]
    with TestClient(app, base_url=str(web.base_url), headers=dict(web.headers), cookies=dict(web.cookies)) as c:
        ruta = f"/api/proyectos/{p}"
        assert c.put(f"{ruta}/recintos", json=cambios(c.get(f"{ruta}/recintos").json())).status_code == 200
        assert aprobar(c, p, c.get(f"{ruta}/recintos").json()["sha256"]).status_code == 201
        yield c, p, ruta


def test_la_propuesta_llega_repasada(casa_nueva, hermes, trabajador, monkeypatch):  # noqa: F811
    c, p, ruta = casa_nueva
    antes = c.get(f"{ruta}/diseno").json()
    assert antes["repasando"] and c.get(ruta).json()["diseno"]["repasando"] and antes["pedidos"] == [], "no es parte de la conversación"
    luz = next(d for d in antes["dispositivos"] if d["tipo"] == "luz")

    def guion(llamar):
        assert len(llamar("leer_instalacion")["dispositivos"]) == len(antes["dispositivos"])
        return llamar("proponer_cambios", operaciones=[{"accion": "mover", "id": luz["id"], "posicion": [luz["posicion"][0] + 0.2, luz["posicion"][1]]}])["aceptado"] and "Centré una luz"
    hermes["guion"] = guion
    assert pedidos.atender_uno(trabajador) and not pedidos.atender_uno(trabajador)

    [cuerpo] = hermes["recibido"]
    partes = cuerpo["messages"][1]["content"]
    assert sum(x["type"] == "image_url" for x in partes) == len(antes["niveles"])
    for privado in ("Ana", ".dxf", p, *(n["nombre"] for n in antes["niveles"])):
        assert privado not in json.dumps(cuerpo["messages"], ensure_ascii=False), privado

    d = c.get(f"{ruta}/diseno").json()
    assert not d["repasando"] and d["numero"] == antes["numero"] + 1 and d["pedidos"] == [] and d["aprobacion"] is None
    assert next(x for x in d["dispositivos"] if x["id"] == luz["id"])["posicion"] != luz["posicion"]

    # Es parte de la propuesta: no cuenta como corrección de la persona, y con otros datos se ubica y se repasa otra vez.
    r = c.post(f"{ruta}/aprobaciones", json={"sha256": d["sha256"], "clave": CLAVE, "etapa": "diseno"})
    assert r.status_code == 201, r.text
    assert c.get(ruta).json()["diseno"]["aprobacion"]["acierto"]["movidos"] == 0
    monkeypatch.setattr(conocimiento, "costumbres", lambda *_: [["Un tomacorriente a cada lado de la cama"]])
    c.post(f"{ruta}/diseno/propuesta", json={"base": d["numero"]})
    assert c.get(f"{ruta}/diseno").json()["repasando"]
    pedidos.atender_uno(trabajador)
    assert "a cada lado de la cama" in hermes["recibido"][-1]["messages"][1]["content"][0]["text"]


def test_si_queda_peor_falla_o_tarda_queda_la_del_programa(casa_nueva, hermes, trabajador, cfg):  # noqa: F811
    c, _, ruta = casa_nueva
    d = c.get(f"{ruta}/diseno").json()
    bano = next(r["id"] for r in d["recintos"] if r["tipo"]["valor"] == "bano")
    del_bano = [x["id"] for x in d["dispositivos"] if x["recinto_id"] == bano and x["tipo"].startswith("toma")]
    quitar = lambda llamar: llamar("proponer_cambios", operaciones=[{"accion": "eliminar", "id": i} for i in del_bano])["aceptado"] and "Quité"  # noqa: E731
    mover = lambda llamar: llamar("proponer_cambios", operaciones=[{"accion": "cambiar", "id": del_bano[0], "altura_m": 1.3}])["aceptado"] and "Subí"  # noqa: E731

    def tarde(llamar):
        mover(llamar)
        with base.conectar(cfg.base_datos) as con:
            con.execute("UPDATE pedidos SET creado = now() - make_interval(secs => %s)", [repaso.ESPERA_S + 1])
        return "Tarde"
    for guion in (quitar, lambda _: None, tarde, lambda _: "Todo bien"):
        hermes["guion"], n = guion, c.get(f"{ruta}/diseno").json()
        assert pedidos.atender_uno(trabajador)
        ahora = c.get(f"{ruta}/diseno").json()
        assert ahora["numero"] == n["numero"] and not ahora["repasando"]
        assert c.post(f"{ruta}/diseno/propuesta", json={"base": n["numero"]}).status_code == 201


def test_lo_de_la_persona_manda(casa_nueva, hermes, trabajador):  # noqa: F811
    c, _, ruta = casa_nueva
    d = c.get(f"{ruta}/diseno").json()
    assert c.post(f"{ruta}/pedidos", json={"base": d["numero"], "texto": "Suba ese"}).status_code == 202
    assert not c.get(f"{ruta}/diseno").json()["repasando"]
    assert pedidos.atender_uno(trabajador) and not pedidos.atender_uno(trabajador)
    assert hermes["recibido"][0]["messages"][0]["content"] == pedidos.INSTRUCCIONES

    # Lo corregido a mano no se repasa.
    e = envio(d)
    e["dispositivos"][0]["altura_m"] = 1.0
    assert c.put(f"{ruta}/diseno", json=e).status_code == 200
    q = c.get(f"{ruta}/requisitos").json()
    assert q and not c.get(f"{ruta}/diseno").json()["repasando"] and not pedidos.atender_uno(trabajador)


def test_limite_del_dia(casa_nueva, monkeypatch):
    c, _, ruta = casa_nueva
    monkeypatch.setattr(repaso, "POR_DIA", 1)
    d = c.get(f"{ruta}/diseno").json()
    assert d["repasando"]
    c.post(f"{ruta}/diseno/propuesta", json={"base": d["numero"]})
    assert not c.get(f"{ruta}/diseno").json()["repasando"]
