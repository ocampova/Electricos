"""API de la interfaz. No calcula ni analiza: guarda, encola y muestra."""
import hashlib
import tempfile
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID

import psycopg
from fastapi import Cookie, Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from electricos.config import Config, desde_entorno
from electricos.flujo import trabajos, usuarios
from electricos.flujo.base import CONEXION, auditar

COOKIE = "sesion"
CABECERAS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class Acceso(BaseModel):
    usuario: str = Field(max_length=200)
    clave: str = Field(max_length=200)


class ProyectoNuevo(BaseModel):
    nombre: str = Field(min_length=1, max_length=200, pattern=r"\S")
    uso: Literal["operacion", "patrones", "reservado"] = "operacion"


def _formato(nombre: str, inicio: bytes) -> str:
    """Comprueba que el contenido corresponda a la extensión."""
    extension = Path(nombre).suffix.lower()
    es_dwg = inicio.startswith(b"AC1")
    if extension == ".dwg" and es_dwg:
        return "dwg"
    if extension == ".dxf" and not es_dwg and (
            inicio.startswith(b"AutoCAD Binary DXF") or b"SECTION" in inicio or inicio.lstrip().startswith(b"999")):
        return "dxf"
    raise HTTPException(415, "El archivo no es un DWG o DXF válido")


# El último trabajo (t) y el último diagnóstico (d) de cada archivo (a).
ULTIMO = """
LEFT JOIN LATERAL (SELECT estado, error FROM trabajos WHERE archivo_id = a.id ORDER BY id DESC LIMIT 1) t ON true
LEFT JOIN LATERAL (SELECT resultado, miniatura, resultado->>'calidad' AS calidad FROM diagnosticos
                   WHERE archivo_id = a.id ORDER BY id DESC LIMIT 1) d ON true"""


def crear_app(cfg: Config) -> FastAPI:
    pool = ConnectionPool(cfg.base_datos, min_size=1, max_size=8, open=False, kwargs=CONEXION,
                          check=ConnectionPool.check_connection)

    @asynccontextmanager
    async def ciclo(_):
        pool.open()
        yield
        pool.close()

    app = FastAPI(title="Electricos", lifespan=ciclo, docs_url=None, redoc_url=None, openapi_url=None)

    def sesion_valida(token: str | None) -> bool:
        if not token:
            return False
        with pool.connection() as con:
            return usuarios.de_sesion(con, token) is not None

    @app.middleware("http")
    async def proteger(request: Request, siguiente):
        if request.method not in ("GET", "HEAD"):
            # Además de SameSite=Strict: solo acepta peticiones de la propia página.
            if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
                return JSONResponse({"detail": "Origen no permitido"}, 403)
            largo = request.headers.get("content-length", "")
            if "transfer-encoding" in request.headers or (largo and not largo.isdigit()):
                return JSONResponse({"detail": "Falta el tamaño del envío"}, 411)
            es_subida = request.url.path.endswith("/archivos")
            # Se revisa antes de recibir el contenido: sin sesión no se aceptan archivos grandes.
            if es_subida and not await run_in_threadpool(sesion_valida, request.cookies.get(COOKIE)):
                return JSONResponse({"detail": "Hay que iniciar sesión"}, 401)
            if int(largo or 0) > (cfg.max_mb * 1024 * 1024 + 10_000 if es_subida else 10_000):
                return JSONResponse({"detail": f"El envío pasa del límite de {cfg.max_mb} MB" if es_subida else "Envío muy grande"}, 413)
        respuesta: Response = await siguiente(request)
        respuesta.headers.update(CABECERAS)
        if request.url.path.startswith("/api/"):
            respuesta.headers["Cache-Control"] = "no-store"
        return respuesta

    def conexion() -> Iterator[psycopg.Connection]:
        with pool.connection() as con:
            yield con

    # scope="function": la transacción se confirma antes de responder.
    Con = Annotated[psycopg.Connection, Depends(conexion, scope="function")]

    def usuario_actual(con: Con, sesion: Annotated[str | None, Cookie()] = None) -> dict:
        usuario = usuarios.de_sesion(con, sesion) if sesion else None
        if usuario is None:
            raise HTTPException(401, "Hay que iniciar sesión")
        return usuario

    Usuario = Annotated[dict, Depends(usuario_actual, scope="function")]

    def buscar(con: psycopg.Connection, consulta: str, id_: UUID) -> dict:
        fila = con.execute(consulta, [id_]).fetchone()
        if fila is None:
            raise HTTPException(404, "No existe")
        return fila

    @app.get("/api/salud")
    def salud(con: Con):
        con.execute("SELECT 1 FROM migraciones LIMIT 1")
        return {"estado": "bien"}

    @app.post("/api/sesion")
    def entrar(datos: Acceso, respuesta: Response):
        # Conexión propia: el intento fallido se guarda aunque la respuesta sea un error.
        with pool.connection() as con:
            try:
                token = usuarios.entrar(con, datos.usuario, datos.clave)
            except usuarios.Bloqueado:
                token = ""
        if token == "":
            raise HTTPException(429, f"Demasiados intentos. Espere {usuarios.MINUTOS_BLOQUEO} minutos")
        if token is None:
            raise HTTPException(401, "Usuario o clave incorrectos")
        respuesta.set_cookie(COOKIE, token, max_age=usuarios.HORAS_SESION * 3600, httponly=True,
                             secure=cfg.cookie_segura, samesite="strict")
        return {}

    @app.delete("/api/sesion")
    def salir(con: Con, respuesta: Response, sesion: Annotated[str | None, Cookie()] = None):
        if sesion:
            usuarios.salir(con, sesion)
        respuesta.delete_cookie(COOKIE)
        return {}

    @app.get("/api/yo")
    def yo(usuario: Usuario):
        return {"nombre": usuario["nombre"]}

    @app.get("/api/proyectos")
    def listar(con: Con, _: Usuario):
        return con.execute(
            "SELECT p.id, p.nombre, p.uso, p.creado, r.* FROM proyectos p CROSS JOIN LATERAL ("
            "SELECT count(*) AS archivos, count(*) FILTER (WHERE t.estado IN ('pendiente', 'en_curso')) AS analizando, "
            "count(*) FILTER (WHERE t.estado = 'fallido' OR d.calidad IN ('baja', 'media')) AS por_revisar, "
            "(array_agg(d.miniatura ORDER BY a.rol, a.subido) FILTER (WHERE d.miniatura IS NOT NULL))[1] AS miniatura "
            f"FROM archivos a {ULTIMO} WHERE a.proyecto_id = p.id) r ORDER BY p.creado DESC").fetchall()

    @app.post("/api/proyectos", status_code=201)
    def crear_proyecto(datos: ProyectoNuevo, con: Con, usuario: Usuario):
        fila = con.execute("INSERT INTO proyectos (nombre, uso, creado_por) VALUES (%s, %s, %s) RETURNING id",
                           [datos.nombre.strip(), datos.uso, usuario["id"]]).fetchone()
        auditar(con, usuario["id"], "proyecto_creado", fila["id"], uso=datos.uso)
        return fila

    @app.get("/api/proyectos/{id_}")
    def ver_proyecto(id_: UUID, con: Con, _: Usuario):
        proyecto = buscar(con, "SELECT id, nombre, uso, creado FROM proyectos WHERE id = %s", id_)
        proyecto["archivos"] = con.execute(
            "SELECT a.id, a.rol, a.nombre_original, a.formato, a.sha256, a.bytes, a.subido, t.estado, t.error, "
            "d.calidad, d.resultado->>'estado' AS lectura, d.resultado->'hallazgos' AS hallazgos, d.miniatura "
            f"FROM archivos a {ULTIMO} "
            "WHERE a.proyecto_id = %s ORDER BY a.subido, a.id", [id_]).fetchall()
        return proyecto

    @app.post("/api/proyectos/{id_}/archivos", status_code=201)
    def subir(id_: UUID, con: Con, usuario: Usuario, archivo: UploadFile,
              rol: Annotated[Literal["arquitectonico", "electrico_historico"], Form()]):
        buscar(con, "SELECT id FROM proyectos WHERE id = %s", id_)
        nombre = Path((archivo.filename or "").replace("\\", "/")).name[:255]
        with tempfile.NamedTemporaryFile(prefix="electricos_") as tmp:
            resumen, inicio, total = hashlib.sha256(), b"", 0
            while bloque := archivo.file.read(1024 * 1024):
                inicio = inicio or bloque[:4096]
                total += len(bloque)
                resumen.update(bloque)
                tmp.write(bloque)
            tmp.flush()
            formato, sha = _formato(nombre, inicio), resumen.hexdigest()
            cfg.almacen.guardar(sha, Path(tmp.name))
        fila = con.execute(
            "INSERT INTO archivos (proyecto_id, rol, nombre_original, formato, sha256, bytes, subido_por) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id",
            [id_, rol, nombre, formato, sha, total, usuario["id"]]).fetchone()
        if fila is None:
            raise HTTPException(409, "Ese archivo ya está en el proyecto")
        trabajos.encolar(con, fila["id"])
        auditar(con, usuario["id"], "archivo_subido", fila["id"], sha256=sha)
        return fila

    @app.get("/api/archivos/{id_}/diagnostico")
    def ver_diagnostico(id_: UUID, con: Con, _: Usuario):
        return buscar(con, "SELECT resultado FROM diagnosticos WHERE archivo_id = %s ORDER BY id DESC LIMIT 1",
                      id_)["resultado"]

    @app.get("/api/archivos/{id_}/dibujo")
    def ver_dibujo(id_: UUID, con: Con, _: Usuario):
        sha = buscar(con, "SELECT dibujo_sha256 FROM diagnosticos WHERE archivo_id = %s ORDER BY id DESC LIMIT 1",
                     id_)["dibujo_sha256"]
        if sha is None:
            raise HTTPException(404, "Este archivo no tiene vista previa")
        contenido = cfg.almacen.abrir(sha)
        return StreamingResponse(iter(lambda: contenido.read(1024 * 256), b""), media_type="application/json",
                                 headers={"Content-Encoding": "gzip"})

    @app.post("/api/archivos/{id_}/diagnostico", status_code=202)
    def repetir(id_: UUID, con: Con, usuario: Usuario):
        buscar(con, "SELECT id FROM archivos WHERE id = %s", id_)
        if not trabajos.encolar(con, id_):
            raise HTTPException(409, "El archivo es reservado o ya se está analizando")
        auditar(con, usuario["id"], "diagnostico_repetido", id_)
        return {}

    @app.get("/api/archivos/{id_}/original")
    def descargar(id_: UUID, con: Con, usuario: Usuario):
        a = buscar(con, "SELECT nombre_original, sha256, bytes FROM archivos WHERE id = %s", id_)
        contenido = cfg.almacen.abrir(a["sha256"])
        auditar(con, usuario["id"], "original_descargado", id_)
        return StreamingResponse(iter(lambda: contenido.read(1024 * 256), b""), media_type="application/octet-stream",
                                 headers={"Content-Length": str(a["bytes"]), "Content-Disposition":
                                          f"attachment; filename*=UTF-8''{quote(a['nombre_original'], safe='')}"})

    @app.api_route("/api/{_:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def no_existe(_: str):
        raise HTTPException(404, "No existe")

    if cfg.web:
        app.mount("/assets", StaticFiles(directory=cfg.web / "assets"))

        @app.get("/{_:path}", include_in_schema=False)
        def interfaz(_: str):
            return FileResponse(cfg.web / "index.html", headers={"Cache-Control": "no-cache"})

    return app


def app() -> FastAPI:
    return crear_app(desde_entorno())
