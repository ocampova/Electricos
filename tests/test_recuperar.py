"""La clave se recupera con un enlace de un solo uso, que solo llega al correo confirmado de la cuenta."""
import dataclasses
import re

import pytest
from fastapi.testclient import TestClient
from test_servidor import CLAVE, cfg, filas  # noqa: F401

from electricos import cli
from electricos.api.app import crear_app
from electricos.flujo import base, correo, recuperar, solicitudes

NUEVA = "otra clave bien larga"


@pytest.fixture
def buzon(monkeypatch):
    enviados = []
    monkeypatch.setattr(correo, "enviar", lambda _, para, asunto, texto: enviados.append((para, texto)))
    return enviados


@pytest.fixture
def con_correo(cfg):  # noqa: F811
    return dataclasses.replace(cfg, url="https://ejemplo.test", correo_clave="x", correo_de="a@ejemplo.test")


@pytest.fixture
def c(con_correo, buzon):
    with TestClient(crear_app(con_correo)) as c:
        yield c


def entrar(c, clave=CLAVE):
    return c.post("/api/sesion", json={"usuario": "ana", "clave": clave}).status_code


def token(buzon):
    return re.search(r"https://ejemplo\.test/#/\w+/(\S+)", buzon[-1][1])[1]


def confirmar(c, buzon, direccion="Ana@Ejemplo.test"):
    assert entrar(c) == 200
    assert c.post("/api/yo/correo", json={"correo": direccion, "clave": CLAVE}).status_code == 200
    assert c.post("/api/recuperaciones/correo", json={"token": token(buzon)}).status_code == 200


def usar(c, t, clave=NUEVA):
    return c.post("/api/recuperaciones/usar", json={"token": t, "clave": clave})


def test_recorrido(c, con_correo, buzon):
    confirmar(c, buzon)
    assert c.get("/api/yo").json()["correo"] == "ana@ejemplo.test"
    with TestClient(crear_app(con_correo)) as otra:
        assert otra.post("/api/recuperaciones", json={"quien": " ANA "}, headers={"host": "malo.test"}).status_code == 202
        assert buzon[-1][0] == "ana@ejemplo.test" and "malo.test" not in buzon[-1][1]
        t = token(buzon)
        assert t not in str(filas(con_correo, "SELECT * FROM recuperaciones")), "solo se guarda la huella"
        for _ in range(10):
            entrar(otra, "mala")
        assert entrar(otra) == 429
        assert otra.post("/api/recuperaciones/ver", json={"token": t}).json() == {"usuario": "ana", "nombre": "Ana Prueba"}
        assert usar(otra, t, "corta").status_code == 400, "no gasta el enlace"
        assert usar(otra, t).status_code == 200
        assert otra.get("/api/yo").status_code == 200, "queda dentro"
        assert c.get("/api/yo").status_code == 401, "cierra las otras sesiones"
        assert usar(otra, t).status_code == 409, "un solo uso"
        assert entrar(otra) == 401 and entrar(otra, NUEVA) == 200


def test_no_revela_que_cuentas_hay(c, buzon):
    respuestas = [c.post("/api/recuperaciones", json={"quien": q}) for q in ("ana", "nadie", "")]
    assert [(r.status_code, r.json()) for r in respuestas] == [(202, {})] * 3
    assert buzon == [], "ana todavía no confirmó un correo"


def test_un_correo_sin_confirmar_no_sirve(c, buzon):
    entrar(c)
    assert c.post("/api/yo/correo", json={"correo": "ana@ejemplo.test", "clave": "mala"}).status_code == 400
    assert c.post("/api/yo/correo", json={"correo": "no es correo", "clave": CLAVE}).status_code == 400
    assert buzon == []
    c.post("/api/yo/correo", json={"correo": "ana@ejemplo.test", "clave": CLAVE})
    assert usar(c, token(buzon)).status_code == 409, "el enlace del correo no cambia la clave"
    c.post("/api/recuperaciones", json={"quien": "ana"})
    assert len(buzon) == 1


def test_limites_y_vencimiento(c, con_correo, buzon):
    confirmar(c, buzon)
    for _ in range(recuperar.POR_HORA + 2):
        c.post("/api/recuperaciones", json={"quien": "ana@ejemplo.test"})
    assert len(buzon) == 1 + recuperar.POR_HORA
    t = token(buzon)
    with base.conectar(con_correo.base_datos) as con:
        con.execute("UPDATE recuperaciones SET vence = now() WHERE usada IS NULL")
    assert usar(c, t).status_code == 409


def test_cambiar_la_clave_anula_los_enlaces(c, buzon):
    confirmar(c, buzon)
    c.post("/api/recuperaciones", json={"quien": "ana"})
    assert c.post("/api/yo/clave", json={"actual": CLAVE, "nueva": NUEVA}).status_code == 200
    assert usar(c, token(buzon)).status_code == 409


def test_si_el_correo_falla(c, buzon, monkeypatch):
    confirmar(c, buzon)

    def falla(*_):
        raise OSError
    monkeypatch.setattr(correo, "enviar", falla)
    assert c.post("/api/recuperaciones", json={"quien": "ana"}).status_code == 202
    assert c.post("/api/yo/correo", json={"correo": "b@ejemplo.test", "clave": CLAVE}).status_code == 502


def test_sin_correo_configurado(cfg):  # noqa: F811
    with TestClient(crear_app(cfg)) as c:
        assert c.get("/api/recuperaciones").json() == {"correo": False}
        assert c.post("/api/recuperaciones", json={"quien": "ana"}).status_code == 409


def test_enlace_del_propietario(cfg, monkeypatch, capsys):  # noqa: F811
    t = "p" * 40
    monkeypatch.setenv("DATABASE_URL", cfg.base_datos)
    monkeypatch.setenv("ELECTRICOS_RECUPERAR_PROPIETARIO", t)
    cli.main(["migrar"])
    with TestClient(crear_app(cfg)) as c:
        assert usar(c, t).status_code == 200
        cli.main(["migrar"])
        assert "ya existía" in capsys.readouterr().out
        assert usar(c, t).status_code == 409, "desplegar otra vez no lo renueva"
    monkeypatch.setenv("ELECTRICOS_RECUPERAR_PROPIETARIO", "corto")
    with pytest.raises(SystemExit):
        cli.main(["migrar"])


def test_el_worker_no_ve_los_enlaces(cfg):  # noqa: F811
    for rol in ("electricos_worker", "electricos_mcp"):
        assert filas(cfg, "SELECT has_table_privilege(%s, 'recuperaciones', 'SELECT') AS lee, "
                          "has_column_privilege(%s, 'usuarios', 'correo', 'SELECT') AS correo", rol, rol) == [
                              {"lee": False, "correo": False}]


def test_el_usuario_que_es_un_correo_sirve(c, con_correo, buzon):
    with base.conectar(con_correo.base_datos) as con:
        con.execute("UPDATE usuarios SET usuario = 'ana@ejemplo.test'")
    c.post("/api/recuperaciones", json={"quien": "Ana@ejemplo.test"})
    assert buzon[-1][0] == "ana@ejemplo.test" and usar(c, token(buzon)).status_code == 200
    assert c.get("/api/yo").json()["correo"] == "ana@ejemplo.test"


def solicitar(c, correo="eva@ejemplo.test", nombre="Eva\nPrueba"):
    return c.post("/api/solicitudes", json={"nombre": nombre, "correo": correo}).status_code


def test_pedir_una_cuenta(c, con_correo, buzon, monkeypatch):
    confirmar(c, buzon)
    buzon.clear()
    with TestClient(crear_app(con_correo)) as eva:
        assert solicitar(eva, "no es correo") == 400
        assert solicitar(eva) == solicitar(eva, "EVA@ejemplo.test") == 202
        assert [p for p, _ in buzon] == ["ana@ejemplo.test"], "un solo aviso, a la propietaria"
        yo = c.get("/api/yo").json()
        equipo = yo["equipos"][0]["id"]
        [s] = c.get(f"/api/equipos/{equipo}").json()["solicitudes"]
        assert yo["solicitudes"] == 1 and s["nombre"] == "Eva Prueba"
        ruta = f"/api/equipos/{equipo}/solicitudes/{s['id']}"

        def falla(*_):
            raise OSError
        with monkeypatch.context() as m:
            m.setattr(correo, "enviar", falla)
            assert c.post(ruta, json={"invitar": True}).status_code == 502
        assert c.get("/api/yo").json()["solicitudes"] == 1, "sigue pendiente"
        assert c.post(ruta, json={"invitar": True}).status_code == 200
        assert c.post(ruta, json={"invitar": True}).status_code == 409
        assert buzon[-1][0] == "eva@ejemplo.test"
        cuenta = {"usuario": "eva", "nombre": "Eva", "clave": CLAVE}
        assert eva.post("/api/invitaciones/aceptar", json={"token": token(buzon), "cuenta": cuenta}).status_code == 200
        yo = eva.get("/api/yo").json()
        assert yo["correo"] == "eva@ejemplo.test" and yo["equipos"][0]["rol"] == "miembro"
        solicitar(eva, "leo@ejemplo.test")
        [s] = c.get(f"/api/equipos/{equipo}").json()["solicitudes"]
        c.patch(f"/api/equipos/{equipo}/miembros/{yo['id']}", json={"rol": "admin"})
        assert eva.get(f"/api/equipos/{equipo}").json()["solicitudes"] == [], "solo las ve la propietaria"
        ruta = f"/api/equipos/{equipo}/solicitudes/{s['id']}"
        assert eva.post(ruta, json={"invitar": True}).status_code == 403
        n = len(buzon)
        assert c.post(ruta, json={"invitar": False}).status_code == 200 and len(buzon) == n


def test_las_solicitudes_tienen_limite(c, con_correo, buzon, monkeypatch):
    confirmar(c, buzon)
    buzon.clear()
    monkeypatch.setattr(solicitudes, "MAX_PENDIENTES", 4)
    monkeypatch.setattr(solicitudes, "AVISOS_POR_DIA", 2)
    for i in range(6):
        assert solicitar(c, f"p{i}@ejemplo.test") == 202
    assert len(buzon) == 2 and len(filas(con_correo, "SELECT 1 FROM solicitudes")) == 4
