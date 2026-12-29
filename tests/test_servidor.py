import hashlib
import os
import re
import socket
import time
from dataclasses import replace

import boto3
import ezdxf
import psycopg
import pytest
import sinteticos
from fastapi.testclient import TestClient
from moto import mock_aws

from electricos.api.app import crear_app
from electricos.config import Config
from electricos.flujo import base, equipos, trabajos, usuarios
from electricos.flujo.almacen import AlmacenLocal, AlmacenS3

CLAVE = "clave de prueba larga"


@pytest.fixture
def cfg(base_datos, tmp_path):
    with base.conectar(base_datos) as con:
        equipos.crear(con, "Uno", usuarios.crear(con, "Ana", "Ana Prueba", CLAVE))
    return Config(base_datos=base_datos, almacen=AlmacenLocal(tmp_path / "almacen"), cookie_segura=False, max_mb=5)


@pytest.fixture
def anonimo(cfg):
    with TestClient(crear_app(cfg)) as c:
        yield c


@pytest.fixture
def web(anonimo):
    assert anonimo.post("/api/sesion", json={"usuario": "ana", "clave": CLAVE}).status_code == 200
    return anonimo


def crear(web, uso="operacion"):
    equipo = web.get("/api/yo").json()["equipos"][0]["id"]
    return web.post("/api/proyectos", json={"equipo": equipo, "nombre": "Casa", "uso": uso}).json()["id"]


def subir(web, proyecto, datos, nombre="planta.dxf"):
    return web.post(f"/api/proyectos/{proyecto}/archivos", data={"rol": "arquitectonico"},
                    files={"archivo": (nombre, datos)})


def filas(cfg, sql, *args):
    with base.conectar(cfg.base_datos) as con:
        return con.execute(sql, args).fetchall()


def test_el_worker_espera_las_migraciones(cfg, monkeypatch):
    base.esperar_base(cfg.base_datos, migrada=True)
    with base.conectar(cfg.base_datos) as con:
        con.execute("DELETE FROM migraciones WHERE nombre = '004_revisiones.sql'")
    monkeypatch.setattr(base, "ESPERA_BASE_S", 0)
    monkeypatch.setattr(base.time, "sleep", lambda _: None)
    base.esperar_base(cfg.base_datos)
    with pytest.raises(SystemExit, match="004_revisiones"):
        base.esperar_base(cfg.base_datos, migrada=True)


def test_migrar_dos_veces(cfg):
    assert base.migrar(cfg.base_datos) == []


def test_base_que_no_responde_no_bloquea(monkeypatch):
    """Un servidor que acepta la conexión y calla, como una base que se está moviendo."""
    monkeypatch.setitem(base.CONEXION, "connect_timeout", 2)
    monkeypatch.setattr(base, "ESPERA_BASE_S", 0)
    with socket.create_server(("127.0.0.1", 0)) as mudo:
        inicio = time.monotonic()
        with pytest.raises(psycopg.OperationalError):
            base.esperar_base(f"postgresql://x@127.0.0.1:{mudo.getsockname()[1]}/x")
        assert time.monotonic() - inicio < 10


def test_rechaza_base_sin_utf8(servidor_pg):
    with psycopg.connect(servidor_pg, autocommit=True) as con:
        con.execute("CREATE DATABASE sin_utf8 ENCODING 'SQL_ASCII' LOCALE 'C' TEMPLATE template0")
    with pytest.raises(SystemExit, match="UTF8"):
        base.migrar(psycopg.conninfo.make_conninfo(servidor_pg, dbname="sin_utf8"))


def test_worker_sobrevive_a_un_error(cfg, monkeypatch):
    llamadas = []

    def procesar(_):
        llamadas.append(1)
        if len(llamadas) == 1:
            raise RuntimeError("inesperado")
        raise SystemExit(0)
    monkeypatch.setattr(trabajos, "procesar_uno", procesar)
    with pytest.raises(SystemExit):
        trabajos.worker(cfg, pausa_s=0)
    assert len(llamadas) == 2


def test_flujo_completo(web, cfg, planta_dxf):
    datos = planta_dxf[1].read_bytes()
    p = crear(web)
    r = subir(web, p, datos, r"C:\Clientes\plañta.dxf")
    assert r.status_code == 201
    a = r.json()["id"]
    [ficha] = web.get(f"/api/proyectos/{p}").json()["archivos"]
    assert (ficha["estado"], ficha["nombre_original"]) == ("pendiente", "plañta.dxf")
    assert web.get(f"/api/archivos/{a}/diagnostico").status_code == 404

    assert trabajos.procesar_uno(cfg) is True
    assert trabajos.procesar_uno(cfg) is True, "el reconocimiento de recintos"
    assert trabajos.procesar_uno(cfg) is False
    [ficha] = web.get(f"/api/proyectos/{p}").json()["archivos"]
    assert (ficha["estado"], ficha["calidad"], ficha["lectura"]) == ("listo", "alta", "leido")
    d = web.get(f"/api/archivos/{a}/diagnostico").json()
    assert d["sha256"] == hashlib.sha256(datos).hexdigest() and d["unidades"]["estado"] == "coincide"

    dibujo = web.get(f"/api/archivos/{a}/dibujo").json()
    assert dibujo["completo"] and dibujo["marcas"]["unidades"]
    assert ficha["miniatura"].startswith("M") and ficha["hallazgos"] == []
    equipo = web.get("/api/yo").json()["equipos"][0]["id"]
    [resumen] = web.get(f"/api/proyectos?equipo={equipo}").json()
    assert (resumen["archivos"], resumen["analizando"], resumen["por_revisar"], resumen["paso"]) == (1, 0, 0, "cuartos")
    assert resumen["miniatura"] == ficha["miniatura"]

    r = web.get(f"/api/archivos/{a}/original")
    assert r.content == datos, "el original se conserva byte por byte"
    assert "pla%C3%B1ta.dxf" in r.headers["content-disposition"]
    acciones = [f["accion"] for f in filas(cfg, "SELECT accion FROM auditoria ORDER BY id")]
    assert acciones == ["usuario_creado", "equipo_creado", "entrada", "proyecto_creado", "archivo_subido", "original_descargado"]

    assert subir(web, p, datos).status_code == 409
    assert web.post(f"/api/archivos/{a}/diagnostico").status_code == 202
    assert web.post(f"/api/archivos/{a}/diagnostico").status_code == 409


def test_reservado_se_guarda_sin_analizar(web, cfg, planta_dxf):
    p = crear(web, "reservado")
    a = subir(web, p, planta_dxf[1].read_bytes()).json()["id"]
    assert web.post(f"/api/archivos/{a}/diagnostico").status_code == 409
    assert trabajos.procesar_uno(cfg) is False


@pytest.mark.parametrize("nombre,datos,estado", [
    ("x.pdf", b"%PDF", 415), ("x.dxf", b"AC1032 es un dwg", 415), ("x.dwg", b"  0\nSECTION", 415),
    ("x.dxf", b"0\nSECTION" + b" " * 6 * 1024 * 1024, 413)])
def test_rechaza_archivos(web, cfg, nombre, datos, estado):
    assert subir(web, crear(web), datos, nombre).status_code == estado
    assert filas(cfg, "SELECT 1 FROM archivos") == []


def test_todo_exige_sesion(anonimo):
    x = "00000000-0000-0000-0000-000000000000"
    publicas = {("GET", "/api/salud"), ("POST", "/api/sesion"), ("DELETE", "/api/sesion"),
                ("POST", "/api/invitaciones/ver"), ("POST", "/api/invitaciones/aceptar"),
                ("GET", "/api/recuperaciones"), ("POST", "/api/recuperaciones"), ("POST", "/api/recuperaciones/ver"),
                ("POST", "/api/recuperaciones/usar"), ("POST", "/api/recuperaciones/correo"),
                ("POST", "/api/solicitudes")}
    vistas = 0
    for r in anonimo.app.routes:
        for metodo in getattr(r, "methods", None) or ():
            if r.path.startswith("/api/") and "{_" not in r.path and (metodo, r.path) not in publicas:
                ruta = re.sub(r"\{\w+\}", x, r.path)
                assert anonimo.request(metodo, ruta, json={}).status_code == 401, (metodo, ruta)
                vistas += 1
    assert vistas >= 15
    assert subir(anonimo, x, b"0\nSECTION").status_code == 401
    anonimo.cookies.set("sesion", "inventada")
    assert anonimo.get("/api/yo").status_code == 401
    assert subir(anonimo, x, b"0\nSECTION").status_code == 401


def test_sesion(anonimo, cfg):
    r = anonimo.post("/api/sesion", json={"usuario": "ana", "clave": CLAVE})
    galleta = r.headers["set-cookie"].lower()
    assert "httponly" in galleta and "samesite=strict" in galleta
    token = anonimo.cookies["sesion"]
    assert token.encode() not in bytes(filas(cfg, "SELECT token_hash FROM sesiones")[0]["token_hash"])
    assert anonimo.get("/api/yo").json()["nombre"] == "Ana Prueba"
    anonimo.delete("/api/sesion")
    anonimo.cookies.set("sesion", token)
    assert anonimo.get("/api/yo").status_code == 401, "salir debe anular el token"


def test_cookie_segura_por_defecto(base_datos, cfg):
    with TestClient(crear_app(Config(base_datos, cfg.almacen))) as c:
        r = c.post("/api/sesion", json={"usuario": "ana", "clave": CLAVE})
        assert "secure" in r.headers["set-cookie"].lower()


def test_sesion_vencida_o_usuario_inactivo(web, cfg):
    for cambio in ("UPDATE sesiones SET vence = now() - interval '1 s'", "UPDATE usuarios SET activo = false"):
        web.post("/api/sesion", json={"usuario": "ana", "clave": CLAVE})
        assert web.get("/api/yo").status_code == 200
        with base.conectar(cfg.base_datos) as con:
            con.execute(cambio)
        assert web.get("/api/yo").status_code == 401


def test_bloqueo_por_intentos(anonimo):
    for _ in range(usuarios.MAX_FALLOS):
        assert anonimo.post("/api/sesion", json={"usuario": "ana", "clave": "mala"}).status_code == 401
    assert anonimo.post("/api/sesion", json={"usuario": "ana", "clave": CLAVE}).status_code == 429


def test_rechaza_otro_origen(web):
    r = web.post("/api/proyectos", json={"nombre": "x"}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403


def test_auditoria_no_se_modifica(cfg):
    for sql in ("UPDATE auditoria SET accion = 'x'", "DELETE FROM auditoria", "TRUNCATE auditoria"):
        with pytest.raises(psycopg.errors.RaiseException), base.conectar(cfg.base_datos) as con:
            con.execute(sql)


def test_clave_corta(cfg):
    with pytest.raises(ValueError), base.conectar(cfg.base_datos) as con:
        usuarios.crear(con, "b", "B", "corta")


def test_dos_workers_no_toman_el_mismo_trabajo(web, cfg, planta_dxf):
    subir(web, crear(web), planta_dxf[1].read_bytes())
    with base.conectar(cfg.base_datos) as uno, base.conectar(cfg.base_datos) as dos:
        assert trabajos.tomar(uno) is not None
        assert trabajos.tomar(dos) is None


def test_trabajo_huerfano_se_retoma_y_luego_se_abandona(web, cfg, planta_dxf):
    subir(web, crear(web), planta_dxf[1].read_bytes())
    envejecer = "UPDATE trabajos SET tomado = now() - interval '1 day'"
    with base.conectar(cfg.base_datos) as con:
        for n in range(1, trabajos.MAX_INTENTOS + 1):
            assert trabajos.tomar(con)["intentos"] == n
            con.execute(envejecer)
        assert trabajos.tomar(con) is None
    assert filas(cfg, "SELECT estado FROM trabajos") == [{"estado": "fallido"}]


def test_almacen_caido_se_reintenta(web, cfg, planta_dxf, monkeypatch):
    subir(web, crear(web), planta_dxf[1].read_bytes())
    monkeypatch.setattr(trabajos, "ESPERA_REINTENTO_S", 0)

    def falla(*_):
        raise OSError("sin red")
    with monkeypatch.context() as m:
        m.setattr(AlmacenLocal, "descargar", falla)
        assert trabajos.procesar_uno(cfg)
    assert filas(cfg, "SELECT estado FROM trabajos") == [{"estado": "pendiente"}]
    assert trabajos.procesar_uno(cfg)
    assert filas(cfg, "SELECT estado, error FROM trabajos ORDER BY id LIMIT 1") == [{"estado": "listo", "error": None}]


def test_apagado_devuelve_el_trabajo(web, cfg, planta_dxf, monkeypatch):
    subir(web, crear(web), planta_dxf[1].read_bytes())

    def apagar(*_):
        raise SystemExit(0)
    monkeypatch.setattr(trabajos, "_aislado", apagar)
    with pytest.raises(SystemExit):
        trabajos.procesar_uno(cfg)
    assert filas(cfg, "SELECT estado, intentos FROM trabajos") == [{"estado": "pendiente", "intentos": 0}]


def test_original_alterado_no_se_analiza(web, cfg, planta_dxf):
    subir(web, crear(web), planta_dxf[1].read_bytes())
    [ruta] = [p for p in cfg.almacen.carpeta.rglob("*") if p.is_file()]
    os.chmod(ruta, 0o600)
    ruta.write_bytes(b"otra cosa")
    trabajos.procesar_uno(cfg)
    [t] = filas(cfg, "SELECT estado, error FROM trabajos")
    assert t["estado"] == "fallido" and "no coincide" in t["error"]


def test_analisis_lento_o_sin_memoria(tmp_path, monkeypatch):
    ruta = tmp_path / "original.dxf"
    sinteticos.vacio().saveas(ruta)
    monkeypatch.setattr(trabajos, "LIMITE_S", 0.05)
    inicio = time.monotonic()
    with pytest.raises(trabajos.ErrorDeTrabajo, match="minutos"):
        trabajos._aislado(tmp_path, "diagnosticar", ruta)
    assert time.monotonic() - inicio < 5
    monkeypatch.setattr(trabajos, "LIMITE_S", 60)
    monkeypatch.setattr(trabajos, "LIMITE_MB", 60)
    with pytest.raises(trabajos.ErrorDeTrabajo, match="memoria"):
        trabajos._aislado(tmp_path, "diagnosticar", ruta)


def test_analisis_no_recibe_credenciales(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "secreto")
    monkeypatch.setenv("ELECTRICOS_S3_SECRET_ACCESS_KEY", "secreto")
    visto = {}

    def espia(*_, env, **__):
        visto.update(env)
        raise trabajos.subprocess.TimeoutExpired("x", 1)
    monkeypatch.setattr(trabajos.subprocess, "run", espia)
    with pytest.raises(trabajos.ErrorDeTrabajo):
        trabajos._aislado(tmp_path, "diagnosticar", tmp_path / "original.dxf")
    assert visto and "secreto" not in visto.values()


def test_almacen_s3(tmp_path):
    origen = tmp_path / "a"
    origen.write_bytes(b"contenido")
    sha = hashlib.sha256(b"contenido").hexdigest()
    credenciales = {"region_name": "us-east-1", "aws_access_key_id": "x", "aws_secret_access_key": "x"}
    with mock_aws():
        boto3.client("s3", **credenciales).create_bucket(Bucket="planos")
        a = AlmacenS3("planos", **credenciales)
        a.guardar(sha, origen)
        origen.write_bytes(b"distinto")
        a.guardar(sha, origen)  # no sobrescribe
        a.descargar(sha, tmp_path / "copia")
        assert (tmp_path / "copia").read_bytes() == b"contenido" == a.abrir(sha).read()


def test_dxf_con_binario_ezdxf(web):
    """Un DXF binario también se acepta."""
    import io
    f = io.BytesIO()
    ezdxf.new("R2018").write(f, fmt="bin")
    assert subir(web, crear(web), f.getvalue()).status_code == 201


def test_una_pestana_vieja_sabe_que_hay_otra_version(cfg, tmp_path):
    (tmp_path / "web" / "assets").mkdir(parents=True)
    (tmp_path / "web" / "index.html").write_text('<script type="module" src="/assets/index-Ab_1-x.js"></script>', "utf-8")
    with TestClient(crear_app(replace(cfg, web=tmp_path / "web"))) as c:
        assert c.get("/api/salud").headers["x-version"] == "index-Ab_1-x.js"
        assert c.get("/api/yo").headers["x-version"] == "index-Ab_1-x.js", "también cuando falla"
    with TestClient(crear_app(cfg)) as c:
        assert "x-version" not in c.get("/api/salud").headers
