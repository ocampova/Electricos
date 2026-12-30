"""Los equipos no se ven entre sí, y las cuentas solo nacen de una invitación."""
import re
from importlib.resources import files

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import conninfo
from test_servidor import CLAVE, crear, filas, subir

from electricos.api.app import crear_app
from electricos.config import Config
from electricos.flujo import base, equipos, trabajos, usuarios
from electricos.flujo.almacen import AlmacenLocal

INICIAL = "i" * 40


@pytest.fixture
def cfg(base_datos, tmp_path):
    return Config(base_datos, AlmacenLocal(tmp_path / "almacen"), cookie_segura=False, invitacion_inicial=INICIAL)


@pytest.fixture
def navegador(cfg):
    """Cada llamada abre un navegador distinto, sin sesión."""
    abiertos = []

    def abrir():
        abiertos.append(TestClient(crear_app(cfg)).__enter__())
        return abiertos[-1]
    yield abrir
    for c in abiertos:
        c.__exit__(None, None, None)


def cuenta(usuario):
    return {"usuario": usuario, "nombre": usuario.title(), "clave": CLAVE}


@pytest.fixture
def ana(navegador):
    c = navegador()
    r = c.post("/api/invitaciones/aceptar", json={"token": INICIAL, "cuenta": cuenta("ana"), "equipo": {"nombre": "Uno"}})
    assert r.status_code == 200, r.text
    c.equipo = r.json()["equipo"]
    return c


def invitar(quien, equipo, rol="miembro"):
    return quien.post(f"/api/equipos/{equipo}/invitaciones", json={"rol": rol}).json()["token"]


def entrar_con(navegador, token, usuario):
    c = navegador()
    r = c.post("/api/invitaciones/aceptar", json={"token": token, "cuenta": cuenta(usuario)})
    assert r.status_code == 200, r.text
    c.equipo, c.id = r.json()["equipo"], c.get("/api/yo").json()["id"]
    return c


def test_primera_cuenta(navegador, cfg):
    c = navegador()
    assert c.post("/api/invitaciones/ver", json={"token": "otra"}).status_code == 409
    assert c.post("/api/invitaciones/ver", json={"token": INICIAL}).json() == {"equipo": None, "rol": "admin"}
    datos = {"token": INICIAL, "cuenta": {**cuenta("ana"), "clave": "corta"}, "equipo": {"nombre": "Uno"}}
    assert "12 caracteres" in c.post("/api/invitaciones/aceptar", json=datos).json()["detail"]
    assert c.post("/api/invitaciones/aceptar", json={"token": INICIAL, "cuenta": cuenta("ana")}).status_code == 400
    assert filas(cfg, "SELECT 1 FROM usuarios") == []
    datos["cuenta"] = cuenta("ana")
    assert c.post("/api/invitaciones/aceptar", json=datos).status_code == 200
    yo = c.get("/api/yo").json()
    assert yo["propietario"] and [(e["nombre"], e["rol"]) for e in yo["equipos"]] == [("Uno", "admin")]
    datos["cuenta"] = cuenta("intrusa")
    assert navegador().post("/api/invitaciones/aceptar", json=datos).status_code == 409, "solo sirve una vez"


def test_sin_invitacion_inicial_configurada(base_datos, tmp_path):
    with TestClient(crear_app(Config(base_datos, AlmacenLocal(tmp_path)))) as c:
        for token in ("", "None"):
            assert c.post("/api/invitaciones/ver", json={"token": token}).status_code == 409


def test_invitar_a_una_companera(ana, navegador, planta_dxf):
    p = crear(ana)
    token = invitar(ana, ana.equipo)
    assert navegador().post("/api/invitaciones/ver", json={"token": token}).json() == {"equipo": "Uno", "rol": "miembro"}
    eva = entrar_con(navegador, token, "eva")
    assert eva.get(f"/api/proyectos/{p}").status_code == 200, "comparten los proyectos del equipo"
    assert subir(eva, p, planta_dxf[1].read_bytes()).status_code == 201
    assert not eva.get("/api/yo").json()["propietario"]
    assert navegador().post("/api/invitaciones/aceptar",
                            json={"token": token, "cuenta": cuenta("otra")}).status_code == 409, "un solo uso"
    # Una integrante no administra.
    assert eva.post(f"/api/equipos/{ana.equipo}/invitaciones", json={"rol": "admin"}).status_code == 403
    assert eva.patch(f"/api/equipos/{ana.equipo}/miembros/{eva.id}", json={"rol": "admin"}).status_code == 403
    assert eva.post("/api/equipos", json={"nombre": "Dos"}).status_code == 403


def test_usuario_repetido_no_gasta_la_invitacion(ana, navegador):
    token = invitar(ana, ana.equipo)
    r = navegador().post("/api/invitaciones/aceptar", json={"token": token, "cuenta": cuenta("ANA")})
    assert r.status_code == 400 and "ya existe" in r.json()["detail"]
    assert ana.post("/api/invitaciones/aceptar", json={"token": token}).status_code == 409, "ya está en el equipo"
    entrar_con(navegador, token, "eva")


def test_otro_equipo_no_ve_nada(ana, navegador, cfg, planta_dxf):
    """Recorre todas las rutas con id: ninguna nueva puede olvidar el permiso."""
    p = crear(ana)
    a = subir(ana, p, planta_dxf[1].read_bytes()).json()["id"]
    trabajos.procesar_uno(cfg)
    dos = ana.post("/api/equipos", json={"nombre": "Dos"}).json()["id"]
    luis = entrar_con(navegador, invitar(ana, dos, "admin"), "luis")
    ana_id = ana.get("/api/yo").json()["id"]
    i = filas(cfg, "INSERT INTO invitaciones (equipo_id, rol, token_hash, creada_por, vence) "
                   "VALUES (%s, 'admin', 'x', %s, now() + interval '1 day') RETURNING id", ana.equipo, ana_id)[0]["id"]
    ids = {"proyectos": p, "archivos": a, "equipos": ana.equipo}
    vistas = 0
    for r in luis.app.routes:
        if not r.path.startswith("/api/") or "{" not in r.path or "{_" in r.path:
            continue
        ruta = re.sub(r"\{(id_|equipo_id)\}", str(ids[r.path.split("/")[2]]), r.path)
        ruta = ruta.replace("{miembro_id}", str(ana_id)).replace("{invitacion_id}", str(i)).replace("{pedido_id}", str(p)).replace("{solicitud_id}", str(p)).replace("{archivo_id}", str(a)).replace("{entrega_id}", str(p))
        assert "{" not in ruta, "ruta nueva: agregarla a esta prueba"
        for metodo in r.methods:
            if ruta.endswith("/simbolos"):
                envio = {"json": {"clave": "x", "tipo": "toma"}}
            elif "/conocimiento/" in ruta and metodo == "PATCH":
                envio = {"json": {"usar": False}}
            elif ruta.endswith("/ubicacion") and metodo == "PUT":
                envio = {"json": {}}
            elif metodo == "PUT":
                envio = {"json": {"base": 1}}
            elif ruta.endswith("/propuesta"):
                envio = {"json": {"base": 1}}
            elif ruta.endswith("/luces"):
                envio = {"json": {"base": 1, "nivel_id": "x", "circuitos": 1}}
            elif ruta.endswith("/copiar"):
                envio = {"json": {"base": 1, "unidad": "A"}}
            elif ruta.endswith("/pedidos"):
                envio = {"json": {"base": 1, "texto": "x"}}
            elif ruta.endswith("/aprendizaje"):
                envio = {"json": {"accion": "adoptar", "huella": "x"}}
            elif "/solicitudes/" in ruta:
                envio = {"json": {"invitar": True}}
            elif ruta.endswith("/volver"):
                envio = {"json": {"numero": 0}}
            elif ruta.endswith("/formas"):
                envio = {"json": {"poligonos": [[[0, 0], [3, 0], [3, 3]]]}}
            elif ruta.endswith("/aprobaciones"):
                envio = {"json": {"sha256": "x", "clave": CLAVE}}
            elif ruta.endswith("/entrega"):
                envio = {"json": {}}
            else:
                envio = ({"data": {"rol": "arquitectonico"}, "files": {"archivo": ("x.dxf", b"0\nSECTION")}}
                         if ruta.endswith("/archivos") else {"json": {"rol": "miembro"}})
            assert luis.request(metodo, ruta, **envio).status_code == 404, (metodo, ruta)
            vistas += 1
    assert vistas >= 37
    assert luis.get(f"/api/proyectos?equipo={ana.equipo}").status_code == 404
    assert luis.post("/api/proyectos", json={"equipo": str(ana.equipo), "nombre": "x"}).status_code == 404
    assert luis.get(f"/api/proyectos?equipo={dos}").json() == []
    assert ana.get(f"/api/archivos/{a}/original").status_code == 200
    assert len(filas(cfg, "SELECT 1 FROM invitaciones WHERE id = %s", i)) == 1


def test_salir_del_equipo_corta_el_acceso(ana, navegador):
    p = crear(ana)
    eva = entrar_con(navegador, invitar(ana, ana.equipo, "admin"), "eva")
    enlace = invitar(eva, ana.equipo, "admin")
    assert ana.delete(f"/api/equipos/{ana.equipo}/miembros/{eva.id}").status_code == 200
    assert eva.get(f"/api/proyectos/{p}").status_code == 404
    assert eva.get("/api/yo").json()["equipos"] == []
    assert eva.post("/api/invitaciones/aceptar", json={"token": enlace}).status_code == 409, "su enlace ya no sirve"


def test_siempre_queda_un_administrador(ana, navegador):
    yo = ana.get("/api/yo").json()["id"]
    ruta = f"/api/equipos/{ana.equipo}/miembros/{yo}"
    assert ana.delete(ruta).status_code == 409
    assert ana.patch(ruta, json={"rol": "miembro"}).status_code == 409
    eva = entrar_con(navegador, invitar(ana, ana.equipo, "admin"), "eva")
    assert ana.delete(ruta).status_code == 200, "con otra administradora sí puede salirse"
    assert [m["usuario"] for m in eva.get(f"/api/equipos/{ana.equipo}").json()["miembros"]] == ["eva"]


def test_invitacion_vencida_o_anulada(ana, cfg):
    token = invitar(ana, ana.equipo)
    [i] = ana.get(f"/api/equipos/{ana.equipo}").json()["invitaciones"]
    assert ana.delete(f"/api/equipos/{ana.equipo}/invitaciones/{i['id']}").status_code == 200
    vencida = invitar(ana, ana.equipo)
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE invitaciones SET vence = now() - interval '1 s'")
    for t in (token, vencida):
        assert ana.post("/api/invitaciones/ver", json={"token": t}).status_code == 409
    assert vencida.encode() not in b"".join(bytes(f["token_hash"]) for f in filas(cfg, "SELECT token_hash FROM invitaciones"))


def test_cambiar_clave(ana, navegador):
    otro = navegador()
    otro.post("/api/sesion", json={"usuario": "ana", "clave": CLAVE})
    nueva = "otra clave bien larga"
    assert ana.post("/api/yo/clave", json={"actual": "mala", "nueva": nueva}).status_code == 400
    assert ana.post("/api/yo/clave", json={"actual": CLAVE, "nueva": "corta"}).status_code == 400
    assert ana.post("/api/yo/clave", json={"actual": CLAVE, "nueva": nueva}).status_code == 200
    assert ana.get("/api/yo").status_code == 200
    assert otro.get("/api/yo").status_code == 401, "cierra las demás sesiones"
    assert otro.post("/api/sesion", json={"usuario": "ana", "clave": nueva}).status_code == 200


def test_reponer_clave_olvidada(ana, cfg):
    with base.conectar(cfg.base_datos) as con:
        usuarios.reponer_clave(con, "ana", "una clave repuesta")
    assert ana.get("/api/yo").status_code == 401
    assert ana.post("/api/sesion", json={"usuario": "ana", "clave": "una clave repuesta"}).status_code == 200


def test_migracion_conserva_lo_existente(servidor_pg):
    """Una base con cuentas y proyectos de antes de los equipos."""
    with psycopg.connect(servidor_pg, autocommit=True) as con:
        con.execute("CREATE DATABASE antes_de_equipos")
    url = conninfo.make_conninfo(servidor_pg, dbname="antes_de_equipos")
    with base.conectar(url) as con:
        con.execute("CREATE TABLE migraciones (nombre text PRIMARY KEY, aplicada timestamptz NOT NULL DEFAULT now())")
        for n in ("001_inicial.sql", "002_dibujos.sql"):
            con.execute((files("electricos.flujo") / "migraciones" / n).read_text(encoding="utf-8"))
            con.execute("INSERT INTO migraciones (nombre) VALUES (%s)", [n])
        for u in ("ana", "eva"):
            con.execute("INSERT INTO usuarios (usuario, nombre, clave_hash) VALUES (%s, %s, 'x')", [u, u])
        con.execute("INSERT INTO proyectos (nombre, uso, creado_por) SELECT 'Casa', 'operacion', id FROM usuarios LIMIT 1")
    assert base.migrar(url) [:1] == ["003_equipos.sql"]
    with base.conectar(url) as con:
        n = con.execute("SELECT count(*) AS n FROM proyectos p JOIN miembros m USING (equipo_id)").fetchone()["n"]
        assert n == 2, "las dos cuentas siguen viendo el proyecto"
        assert con.execute("SELECT count(*) AS n FROM usuarios WHERE propietario").fetchone()["n"] == 1
        assert equipos.de_usuario(con, con.execute("SELECT id FROM usuarios LIMIT 1").fetchone()["id"])
