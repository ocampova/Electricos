"""El asistente propone con sus dos herramientas. No aprueba, no ve nombres y no sale de lo que se le dio."""
import asyncio
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import psycopg
import pytest
import uvicorn
from fastapi.testclient import TestClient
from psycopg import conninfo
from test_diseno import campos_de_plano, casa, envio  # noqa: F401
from test_recintos import aprobar, cambios, leido, planta_dxf, procesar  # noqa: F401
from test_requisitos import listo  # noqa: F401
from test_servidor import anonimo, cfg, web  # noqa: F401

from electricos.api.app import crear_app
from electricos.config import Config
from electricos.diseno.cambios import Operacion, aplicar, contar
from electricos.diseno.propuesta import proponer
from electricos.flujo import base, pedidos
from electricos.mcp_servidor import HERRAMIENTAS
from electricos.mcp_servidor import crear_app as crear_mcp
from electricos.modelo import Proyecto

SECRETO = "s" * 40


@pytest.fixture(scope="module")
def p(casa):  # noqa: F811
    return Proyecto(**proponer(campos_de_plano(casa[0])))


def op(accion, **k):
    return Operacion(accion=accion, **k)


# --- Las operaciones ---

def test_agregar_mover_cambiar_y_eliminar(p):
    cuarto = next(r for r in p.recintos if r.tipo.valor == "dormitorio")
    centro = tuple(sum(q[i] for q in cuarto.poligono) / len(cuarto.poligono) for i in (0, 1))
    toma, luz = (next(d for d in p.dispositivos if d.tipo == t) for t in ("toma", "luz"))
    estado, errores = aplicar(p, [
        op("agregar", id="n1", tipo="luz", posicion=centro, nivel_id=cuarto.nivel_id), op("agregar", tipo="apagador", posicion=centro, nivel_id=cuarto.nivel_id, controla=["n1"]),
        op("cambiar", id=toma.id, altura_m=0.9), op("eliminar", id=luz.id), op("mover", id="T1", posicion=tuple(v + 0.3 for v in p.tableros[0].posicion))])
    assert errores == []
    d = {x["id"]: x for x in estado["dispositivos"]}
    assert d["A1"]["posicion"] == pytest.approx(centro, abs=1e-3) and d["A1"]["circuito_id"], "toma el circuito de las luces vecinas"
    assert d["A2"]["controla"] == ["A1"] and d["A2"]["circuito_id"] is None
    from shapely import Point, Polygon
    assert Polygon(cuarto.poligono).exterior.distance(Point(d["A2"]["posicion"])) < 0.01, "lo de pared queda en la pared"
    assert d[toma.id]["altura_m"] == 0.9 and luz.id not in d and not [x for x in d.values() if luz.id in x["controla"]]
    assert estado["tableros"][0]["posicion"] != p.tableros[0].posicion


def test_no_queda_una_cosa_encima_de_otra(p):
    toma = next(d for d in p.dispositivos if d.tipo == "toma")
    estado, errores = aplicar(p, [op("agregar", tipo="toma", posicion=toma.posicion, nivel_id=toma.nivel_id)] * 2)
    assert errores == []
    d = {x["id"]: x["posicion"] for x in estado["dispositivos"]}
    for a, b in (("A1", toma.id), ("A2", toma.id), ("A1", "A2")):
        assert 0.24 < ((d[a][0] - d[b][0]) ** 2 + (d[a][1] - d[b][1]) ** 2) ** 0.5 < 1.5


def test_otro_tablero(p):
    """Se puede pedir un tablero en una planta que no tiene, moverlo y quitarlo."""
    arriba = p.niveles[0].model_copy(update={"id": "arriba"})
    copia = p.model_copy(update={"niveles": [*p.niveles, arriba], "recintos": [*p.recintos, *(
        r.model_copy(update={"id": f"{r.id}-2", "nivel_id": "arriba"}) for r in p.recintos)]})
    q = p.tableros[0].posicion
    estado, errores = aplicar(copia, [op("agregar", id="n1", tipo="tablero", posicion=q, nivel_id="arriba"), op("mover", id="n1", posicion=(q[0] + 1, q[1]))])
    assert errores == [] and [(t["id"], t["nivel_id"]) for t in estado["tableros"]] == [("T1", p.niveles[0].id), ("T2", "arriba")]
    estado, errores = aplicar(copia, [op("agregar", id="n1", tipo="tablero", posicion=q, nivel_id="arriba"), op("eliminar", id="T2")])
    assert errores == [] and len(estado["tableros"]) == 1


def test_operaciones_que_no_se_pueden(p):
    toma = next(d for d in p.dispositivos if d.tipo == "toma")
    malas = [op("mover", id="nadie", posicion=(1, 1)), op("eliminar", id="T1"), op("agregar", tipo="nave", posicion=(1, 1)), op("agregar", tipo="tablero", posicion=(1, 1)),
             op("agregar", tipo="toma", posicion=(900, 900), nivel_id=p.niveles[0].id), op("cambiar", id=toma.id, circuito_id="C99"),
             op("cambiar", id=toma.id, controla=[]), op("mover", id=toma.id)]
    estado, errores = aplicar(p, malas)
    assert [e.split(":")[0] for e in errores] == [f"Operación {i}" for i in range(1, len(malas) + 1)]
    assert len(estado["dispositivos"]) == len(p.dispositivos), "lo que falla no deja nada a medias"
    for x in (float("nan"), float("inf")):
        with pytest.raises(ValueError):
            op("mover", id="a", posicion=(x, 0))


# --- El servicio completo ---

def servir(app):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    u = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    threading.Thread(target=u.run, kwargs={"sockets": [s]}, daemon=True).start()
    while not u.started:
        time.sleep(0.02)
    return u, f"http://127.0.0.1:{s.getsockname()[1]}/mcp"


@pytest.fixture
def mcp(cfg):  # noqa: F811
    """El servicio con su propio rol de la base, como en Railway."""
    base.dar_clave(cfg.base_datos, "electricos_mcp", "m" * 30)
    limitada = conninfo.make_conninfo(cfg.base_datos, user="electricos_mcp", password="m" * 30)
    u, url = servir(crear_mcp(limitada, SECRETO))
    yield url, limitada
    u.should_exit = True


def con_herramientas(url, *llamadas, clave=SECRETO):
    """Un cliente MCP de verdad. Devuelve los nombres de las herramientas y lo que contestó cada llamada."""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async def ir():
        async with httpx.AsyncClient(headers={"Authorization": f"Bearer {clave}"}) as http, streamable_http_client(url, http_client=http) as canal:
            async with ClientSession(canal[0], canal[1]) as s:
                await s.initialize()
                nombres = [t.name for t in (await s.list_tools()).tools]
                return nombres, [await s.call_tool(n, a) for n, a in llamadas]
    return asyncio.run(ir())


@pytest.fixture
def hermes(mcp):
    """Un Hermes de mentira: contesta como su API y usa las herramientas de verdad, según `guion`."""
    estado = {"guion": lambda pedido, llamar: "Listo", "recibido": []}

    class Api(BaseHTTPRequestHandler):
        def do_POST(self):
            cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            estado["recibido"].append((self.headers["Authorization"], cuerpo))
            pedido = cuerpo["messages"][1]["content"].split("\n")[0].split(": ")[1]
            llamar = lambda n, **k: json.loads(con_herramientas(mcp[0], (n, {"pedido": pedido, **k}))[1][0].content[0].text)  # noqa: E731
            texto = estado["guion"](pedido, llamar)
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
def trabajador(cfg, hermes):  # noqa: F811
    """El worker, con su rol limitado."""
    base.dar_clave(cfg.base_datos, "electricos_worker", "k" * 30)
    return Config(**{**cfg.__dict__, "base_datos": conninfo.make_conninfo(cfg.base_datos, user="electricos_worker", password="k" * 30),
                     "hermes_url": hermes["url"], "hermes_clave": "clave-hermes"})


@pytest.fixture
def con_asistente(cfg, hermes, web):  # noqa: F811
    app = crear_app(Config(**{**cfg.__dict__, "hermes_url": hermes["url"], "hermes_clave": "clave-hermes"}))
    with TestClient(app, base_url=str(web.base_url), headers=dict(web.headers), cookies=dict(web.cookies)) as c:
        yield c


def test_sin_configurar_no_se_ofrece(web, listo):  # noqa: F811
    p_, _, r = listo
    assert web.get(f"/api/proyectos/{p_}/diseno").json()["asistente"] is False
    assert web.post(f"/api/proyectos/{p_}/pedidos", json={"base": r["numero"], "texto": "x"}).status_code == 404


def test_un_pedido_de_principio_a_fin(con_asistente, cfg, listo, hermes, trabajador):  # noqa: F811
    p_, _, r = listo
    ruta = f"/api/proyectos/{p_}"
    antes = con_asistente.get(f"{ruta}/diseno").json()
    assert antes["asistente"] and antes["pedidos"] == []
    toma, luz = (next(d for d in antes["dispositivos"] if d["tipo"] == t) for t in ("toma", "luz"))

    def guion(pedido, llamar):
        leido_ = llamar("leer_instalacion")
        assert len(leido_["dispositivos"]) == len(antes["dispositivos"])
        # Ni el nombre del proyecto, ni el del plano, ni los de las plantas, ni quién lo pide.
        texto = json.dumps(leido_, ensure_ascii=False)
        for privado in ("Ana", "dxf", p_, *(n["nombre"] for n in antes["niveles"])):
            assert privado not in texto, privado
        malo = llamar("proponer_cambios", operaciones=[{"accion": "eliminar", "id": "nadie"}])
        assert malo["aceptado"] is False and malo["errores"]
        bien = llamar("proponer_cambios", operaciones=[{"accion": "cambiar", "id": toma["id"], "altura_m": 1.2}, {"accion": "mover", "id": luz["id"], "posicion": [luz["posicion"][0] + 0.1, 3]},
                                                        {"accion": "agregar", "tipo": "luz", "posicion": [2, 3]}])
        assert bien["aceptado"] and bien["resultado"] == {"agregados": 1, "movidos": 1, "cambiados": 1, "eliminados": 0}, bien
        return "Subí un tomacorriente a 1,20 m."
    hermes["guion"] = guion

    assert con_asistente.post(f"{ruta}/pedidos", json={"base": 1, "texto": "x"}).status_code == 409
    assert con_asistente.post(f"{ruta}/pedidos", json={"base": r["numero"], "texto": "  "}).status_code == 422
    assert con_asistente.post(f"{ruta}/pedidos", json={"base": r["numero"], "texto": "Suba ese tomacorriente"}).status_code == 202
    assert con_asistente.post(f"{ruta}/pedidos", json={"base": r["numero"], "texto": "Otro"}).status_code == 400, "uno a la vez"
    assert con_asistente.get(f"{ruta}/pedidos/ultimo").json()["estado"] == "pendiente"
    assert pedidos.atender_uno(trabajador) and not pedidos.atender_uno(trabajador)

    k = con_asistente.get(f"{ruta}/pedidos/ultimo").json()
    assert (k["estado"], k["respuesta"], k["revision"]) == ("listo", "Subí un tomacorriente a 1,20 m.", r["numero"] + 1)
    d = con_asistente.get(f"{ruta}/diseno").json()
    cambiado = next(x for x in d["dispositivos"] if x["id"] == toma["id"])
    assert cambiado["altura_m"]["valor"] == 1.2 and cambiado["altura_m"]["origen"] == "asistente" and cambiado["procedencia"]["origen"] == "propuesto"
    assert d["aprobacion"] is None, "lo del asistente llega sin aprobar"
    clave, cuerpo = hermes["recibido"][0]
    assert clave == "Bearer clave-hermes" and p_ not in json.dumps(cuerpo)

    assert con_asistente.post(f"{ruta}/pedidos/{p_}/deshacer").status_code == 409
    assert con_asistente.post(f"{ruta}/pedidos/{k['id']}/deshacer").status_code == 201
    d = con_asistente.get(f"{ruta}/diseno").json()
    assert next(x for x in d["dispositivos"] if x["id"] == toma["id"]) == toma
    assert con_asistente.post(f"{ruta}/pedidos/{k['id']}/deshacer").status_code == 409, "una sola vez"

    # Lo siguiente es la misma conversación: el asistente sabe qué se dijo y que se deshizo.
    hermes["guion"] = lambda *_: "Entendido"
    con_asistente.post(f"{ruta}/pedidos", json={"base": d["numero"], "texto": "Sí, ese"})
    assert pedidos.atender_uno(trabajador)
    mensaje = hermes["recibido"][-1][1]["messages"][1]["content"]
    assert "Persona: Suba ese tomacorriente\nUsted (la persona lo deshizo): Subí un tomacorriente a 1,20 m." in mensaje and mensaje.endswith("ahora:\nSí, ese")
    d = con_asistente.get(f"{ruta}/diseno").json()
    assert [(x["texto"], x["respuesta"], x["deshecho"]) for x in d["pedidos"]] == [("Suba ese tomacorriente", "Subí un tomacorriente a 1,20 m.", True), ("Sí, ese", "Entendido", False)]
    assert "Conversación" not in hermes["recibido"][0][1]["messages"][1]["content"]


def test_si_algo_cambia_o_falla_no_se_aplica(con_asistente, cfg, listo, hermes, trabajador):  # noqa: F811
    p_, _, r = listo
    ruta = f"/api/proyectos/{p_}"
    d = con_asistente.get(f"{ruta}/diseno").json()
    uno = d["dispositivos"][0]["id"]

    def guion(pedido, llamar):
        assert llamar("proponer_cambios", operaciones=[{"accion": "eliminar", "id": uno}])["aceptado"]
        e = envio(d)
        e["dispositivos"][1]["altura_m"] = 1.0
        assert con_asistente.put(f"{ruta}/diseno", json=e).status_code == 200
        return "Quité uno"
    hermes["guion"] = guion
    con_asistente.post(f"{ruta}/pedidos", json={"base": r["numero"], "texto": "Quite ese"})
    pedidos.atender_uno(trabajador)
    k = con_asistente.get(f"{ruta}/pedidos/ultimo").json()
    assert k["estado"] == "fallido" and "Alguien guardó" in k["respuesta"] and k["revision"] is None
    n = con_asistente.get(f"{ruta}/diseno").json()
    assert uno in {x["id"] for x in n["dispositivos"]}

    hermes["guion"] = lambda *_: None
    con_asistente.post(f"{ruta}/pedidos", json={"base": n["numero"], "texto": "Otra cosa"})
    pedidos.atender_uno(trabajador)
    k = con_asistente.get(f"{ruta}/pedidos/ultimo").json()
    assert k["estado"] == "fallido" and "no está disponible" in k["respuesta"]
    assert con_asistente.get(f"{ruta}/diseno").json()["numero"] == n["numero"]


def test_solo_sus_herramientas(mcp, listo):  # noqa: F811
    url, _ = mcp
    nombres, [r] = con_herramientas(url, ("leer_instalacion", {"pedido": "00000000-0000-4000-8000-000000000000"}))
    assert tuple(nombres) == HERRAMIENTAS == ("leer_instalacion", "proponer_cambios"), "una herramienta más hay que decidirla, no solo agregarla"
    assert r.is_error and "no está abierto" in r.content[0].text, "un pedido que no existe o ya se cerró no se puede leer, y el asistente sabe por qué"
    assert httpx.post(url, json={}).status_code == 401
    assert httpx.post(url, json={}, headers={"Authorization": "Bearer otra"}).status_code == 401


def test_el_rol_del_asistente_no_puede_nada_mas(mcp, listo, cfg):  # noqa: F811
    _, limitada = mcp
    prohibido = ("SELECT * FROM usuarios", "SELECT * FROM aprobaciones", "SELECT * FROM proyectos", "SELECT * FROM archivos", "SELECT texto FROM pedidos", "SELECT * FROM criterios",
                 "INSERT INTO aprobaciones (proyecto_id) VALUES (gen_random_uuid())", "INSERT INTO revisiones (numero) VALUES (1)", "UPDATE pedidos SET estado = 'listo'",
                 "INSERT INTO criterios (numero) VALUES (1)", "INSERT INTO auditoria (accion) VALUES ('x')", "UPDATE sesiones SET vence = now()")
    for orden in prohibido:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), base.conectar(limitada) as con:
            con.execute(orden)
    with base.conectar(cfg.base_datos) as con:
        puede = {(f["t"], f["p"]) for f in con.execute(
            "SELECT table_name AS t, privilege_type AS p FROM information_schema.column_privileges WHERE grantee = 'electricos_mcp'")}
    assert puede == {("migraciones", "SELECT"), ("revisiones", "SELECT"), ("pedidos", "SELECT"), ("pedidos", "UPDATE")}


def test_limite_de_consultas(con_asistente, cfg, listo):  # noqa: F811
    p_, _, r = listo
    con_asistente.post(f"/api/proyectos/{p_}/pedidos", json={"base": r["numero"], "texto": "x"})
    with base.conectar(cfg.base_datos) as con:
        k = pedidos.tomar(con)
        for _ in range(pedidos.MAX_LLAMADAS):
            pedidos.leer(con, str(k["id"]))
        with pytest.raises(ValueError):
            pedidos.leer(con, str(k["id"]))
        # Uno que se quedó a medias no bloquea el proyecto para siempre.
        con.execute("UPDATE pedidos SET tomado = now() - interval '1 hour'")
        assert pedidos.tomar(con) is None
    assert con_asistente.get(f"/api/proyectos/{p_}/pedidos/ultimo").json()["estado"] == "fallido"


def test_contar(p):
    d = p.dispositivos
    movido = d[0].model_copy(update={"posicion": (0.0, 0.0)})
    assert contar(d, [movido, *d[2:]]) == {"agregados": 0, "movidos": 1, "cambiados": 0, "eliminados": 1}
