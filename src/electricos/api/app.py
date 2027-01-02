"""API de la interfaz. No abre planos: guarda, encola y muestra."""
import hashlib
import io
import re
import tempfile
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID

import psycopg
from fastapi import BackgroundTasks, Cookie, Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field, ValidationError

from electricos.config import Config, desde_entorno
from electricos.extract.mapeo import cargar
from electricos.flujo import aprender, calculo, conocimiento, diseno, equipos, pedidos, recuperar, requisitos, revisiones, segunda, solicitudes, trabajos, ubicaciones, usuarios
from electricos.flujo.base import CONEXION, auditar
from electricos.memoria import Desfasada, escribir as escribir_memoria
from electricos.modelo import Punto
from electricos.ubicacion import Ubicacion

COOKIE = "sesion"
CABECERAS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class Acceso(BaseModel):
    usuario: str = Field(max_length=200)
    clave: str = Field(max_length=200)


class ClaveNueva(BaseModel):
    actual: str = Field(max_length=200)
    nueva: str = Field(max_length=200)


class Olvido(BaseModel):
    quien: str = Field(max_length=200)


class Solicitud(BaseModel):
    nombre: str = Field(min_length=1, max_length=100, pattern=r"\S")
    correo: str = Field(max_length=200)


class Respuesta(BaseModel):
    invitar: bool


class Correo(BaseModel):
    correo: str = Field(max_length=200)
    clave: str = Field(max_length=200)


class EquipoNuevo(BaseModel):
    nombre: str = Field(min_length=1, max_length=100, pattern=r"\S")


class Rol(BaseModel):
    rol: Literal["admin", "miembro"]


class Invitacion(BaseModel):
    token: str = Field(max_length=200)


class Reposicion(Invitacion):
    clave: str = Field(max_length=200)


class Cuenta(BaseModel):
    usuario: str = Field(max_length=200)
    nombre: str = Field(max_length=200)
    clave: str = Field(max_length=200)


class Aceptar(Invitacion):
    cuenta: Cuenta | None = None  # sin ella, se une la cuenta que tiene la sesión abierta
    equipo: EquipoNuevo | None = None  # solo para la primera cuenta


class Formas(BaseModel):
    poligonos: list[list[Punto]] = Field(min_length=1, max_length=2)
    corte: tuple[Punto, Punto] | None = None


class Propuesta(BaseModel):
    base: int = Field(ge=1)


class Luces(Propuesta):
    nivel_id: str = Field(max_length=40)
    circuitos: int = Field(ge=1, le=60)
    unidad: str | None = Field(default=None, max_length=2)


class Planta(Propuesta):
    nivel_id: str = Field(max_length=40)


class Descartada(BaseModel):
    sugerencia: int = Field(ge=1, le=100)


class Copiar(Propuesta):
    unidad: str = Field(max_length=1)


class Aprobacion(BaseModel):
    etapa: Literal["recintos", "diseno"] = "recintos"
    sha256: str = Field(max_length=64)
    clave: str = Field(max_length=200)
    especial: bool = False  # sus correcciones no sirven para aprender


class Pedido(Propuesta):
    texto: str = Field(min_length=1, max_length=pedidos.MAX_TEXTO, pattern=r"\S")


class Decision(BaseModel):
    accion: Literal["adoptar", "descartar"]
    huella: str = Field(max_length=16)


class Version(BaseModel):
    numero: int = Field(ge=0)


class Usar(BaseModel):
    usar: bool


class SimboloDicho(BaseModel):
    clave: str = Field(min_length=1, max_length=300)
    tipo: str | None = Field(max_length=40)  # null olvida lo que se había dicho


class Entrega(BaseModel):
    archivo: UUID | None = None  # el DXF final, si hubo retoques


class Reconocimiento(BaseModel):
    metros_por_unidad: float | None = Field(default=None, gt=1e-6, lt=1e3, allow_inf_nan=False)
    todas: bool = Field(default=False, description="Usar también las copias de una misma casa.")


class ProyectoNuevo(BaseModel):
    equipo: UUID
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


async def cuerpo(request: Request) -> bytes:
    """El JSON tal como llegó: lo valida el modelo estricto del contrato."""
    return await request.body()


# El último análisis (t), el último reconocimiento de recintos (r) y el último diagnóstico (d) de cada archivo (a).
ULTIMO = """
LEFT JOIN LATERAL (SELECT estado, error FROM trabajos WHERE archivo_id = a.id AND tipo = 'diagnosticar'
                   ORDER BY id DESC LIMIT 1) t ON true
LEFT JOIN LATERAL (SELECT estado, error FROM trabajos WHERE archivo_id = a.id AND tipo = 'reconocer'
                   ORDER BY id DESC LIMIT 1) r ON true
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

    # El programa que carga la página: una pestaña abierta desde antes compara el suyo y sabe que hay otro.
    programa = re.search(r"/assets/(index-[\w-]+\.js)", (cfg.web / "index.html").read_text("utf-8")) if cfg.web else None
    version = programa and programa[1]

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
            limite = cfg.max_mb * 1024 * 1024 + 10_000 if es_subida else 2_000_000 if request.url.path.endswith(("/recintos", "/formas", "/requisitos", "/diseno", "/ubicacion")) else 10_000
            if int(largo or 0) > limite:
                return JSONResponse({"detail": f"El envío pasa del límite de {cfg.max_mb} MB" if es_subida else "Envío muy grande"}, 413)
        respuesta: Response = await siguiente(request)
        respuesta.headers.update(CABECERAS)
        if request.url.path.startswith("/api/"):
            respuesta.headers["Cache-Control"] = "no-store"
            if version:
                respuesta.headers["X-Version"] = version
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

    # Lo ajeno responde igual que lo inexistente. Toda ruta con un id pasa por una de estas tres funciones.
    def exigir_equipo(con: psycopg.Connection, usuario: dict, equipo_id: UUID, admin: bool = False) -> str:
        rol = equipos.rol(con, equipo_id, usuario["id"])
        if rol is None:
            raise HTTPException(404, "No existe")
        if admin and rol != "admin":
            raise HTTPException(403, "Solo quien administra el equipo puede hacer esto")
        return rol

    def exigir_proyecto(con: psycopg.Connection, usuario: dict, id_: UUID) -> dict:
        fila = con.execute("SELECT p.id, p.nombre, p.uso, p.creado, p.equipo_id FROM proyectos p JOIN miembros m "
                           "ON m.equipo_id = p.equipo_id AND m.usuario_id = %s WHERE p.id = %s AND p.eliminado IS NULL",
                           [usuario["id"], id_]).fetchone()
        if fila is None:
            raise HTTPException(404, "No existe")
        return fila

    def exigir_archivo(con: psycopg.Connection, usuario: dict, id_: UUID) -> dict:
        fila = con.execute("SELECT a.id, a.proyecto_id, a.rol, a.reemplazado, a.nombre_original, a.sha256, a.bytes FROM archivos a "
                           "JOIN proyectos p ON p.id = a.proyecto_id JOIN miembros m "
                           "ON m.equipo_id = p.equipo_id AND m.usuario_id = %s WHERE a.id = %s AND p.eliminado IS NULL",
                           [usuario["id"], id_]).fetchone()
        if fila is None:
            raise HTTPException(404, "No existe")
        return fila

    def ultimo_diagnostico(con: psycopg.Connection, archivo_id: UUID) -> dict:
        fila = con.execute("SELECT resultado, dibujo_sha256 FROM diagnosticos WHERE archivo_id = %s "
                           "ORDER BY id DESC LIMIT 1", [archivo_id]).fetchone()
        if fila is None:
            raise HTTPException(404, "Todavía no hay análisis")
        return fila

    def poner_cookie(respuesta: Response, token: str) -> None:
        respuesta.set_cookie(COOKIE, token, max_age=usuarios.HORAS_SESION * 3600, httponly=True,
                             secure=cfg.cookie_segura, samesite="strict")

    @app.exception_handler(equipos.NoSePuede)
    def no_se_puede(_: Request, e: equipos.NoSePuede):
        return JSONResponse({"detail": str(e)}, 409)

    @app.exception_handler(revisiones.CambioInvalido)
    def cambio_invalido(_: Request, e: revisiones.CambioInvalido):
        return JSONResponse({"detail": str(e)}, 400)

    @app.exception_handler(revisiones.Desactualizada)
    def desactualizada(_: Request, __: revisiones.Desactualizada):
        return JSONResponse({"detail": "Alguien guardó otros cambios. Recargue la página para verlos"}, 409)

    @app.exception_handler(conocimiento.Entregado)
    def entregado(_: Request, __: conocimiento.Entregado):
        return JSONResponse({"detail": "Este proyecto está entregado. Para cambiarlo hay que reabrirlo desde su página"}, 409)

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
        poner_cookie(respuesta, token)
        return {}

    @app.delete("/api/sesion")
    def salir(con: Con, respuesta: Response, sesion: Annotated[str | None, Cookie()] = None):
        if sesion:
            usuarios.salir(con, sesion)
        respuesta.delete_cookie(COOKIE)
        return {}

    @app.get("/api/yo")
    def yo(con: Con, usuario: Usuario):
        return {**usuario, "correo_activo": cfg.correo_clave is not None,
                "solicitudes": len(solicitudes.pendientes(con)) if usuario["propietario"] else 0, "equipos": equipos.de_usuario(con, usuario["id"])}

    @app.post("/api/yo/clave")
    def cambiar_clave(datos: ClaveNueva, usuario: Usuario, sesion: Annotated[str, Cookie()]):
        with pool.connection() as con:  # propia, como al entrar
            try:
                cambiada = usuarios.cambiar_clave(con, usuario["usuario"], datos.actual, datos.nueva, sesion)
                error = None if cambiada else (400, "La clave actual no es correcta")
            except usuarios.Bloqueado:
                error = 429, f"Demasiados intentos. Espere {usuarios.MINUTOS_BLOQUEO} minutos"
            except ValueError as e:
                error = 400, str(e)
        if error:
            raise HTTPException(*error)
        return {}

    @app.post("/api/yo/correo")
    def poner_correo(datos: Correo, usuario: Usuario):
        """Pide la clave: quien controla el correo puede cambiarla."""
        if cfg.correo_clave is None:
            raise HTTPException(409, "El correo no está configurado")
        with pool.connection() as con:  # propia, como al entrar
            try:
                valida = usuarios.verificar(con, usuario["usuario"], datos.clave)
                error = None if valida else (400, "La clave no es correcta")
                if valida:
                    direccion, token = recuperar.pedir_correo(con, usuario, datos.correo)
            except usuarios.Bloqueado:
                error = 429, f"Demasiados intentos. Espere {usuarios.MINUTOS_BLOQUEO} minutos"
            except ValueError as e:
                error = 400, str(e)
        if error:
            raise HTTPException(*error)
        try:
            recuperar.enviar_confirmacion(cfg, direccion, token)
        except OSError as e:
            raise HTTPException(502, "No se pudo enviar el correo. Intente más tarde") from e
        return {}

    @app.post("/api/solicitudes", status_code=202)
    def pedir_cuenta(datos: Solicitud, tareas: BackgroundTasks):
        if cfg.correo_clave is None:
            raise HTTPException(409, "El correo no está configurado")
        try:
            direccion = usuarios.limpiar_correo(datos.correo)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        tareas.add_task(solicitudes.pedir, pool, cfg, datos.nombre, direccion)
        return {}

    @app.post("/api/equipos/{equipo_id}/solicitudes/{solicitud_id}")
    def decidir_solicitud(equipo_id: UUID, solicitud_id: UUID, datos: Respuesta, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id, admin=True)
        if not usuario["propietario"]:
            raise HTTPException(403, "Solo la persona propietaria del sistema puede hacer esto")
        try:
            solicitudes.decidir(con, cfg, solicitud_id, equipo_id, datos.invitar, usuario["id"])
        except OSError as e:
            raise HTTPException(502, "No se pudo enviar la invitación. Intente más tarde") from e
        return {}

    @app.get("/api/recuperaciones")
    def hay_recuperacion():
        return {"correo": cfg.correo_clave is not None}

    @app.post("/api/recuperaciones", status_code=202)
    def olvide(datos: Olvido, tareas: BackgroundTasks):
        if cfg.correo_clave is None:
            raise HTTPException(409, "El correo no está configurado")
        tareas.add_task(recuperar.pedir, pool, cfg, datos.quien)
        return {}

    @app.post("/api/recuperaciones/ver")
    def ver_recuperacion(datos: Invitacion, con: Con):
        return recuperar.ver(con, datos.token)

    @app.post("/api/recuperaciones/usar")
    def usar_recuperacion(datos: Reposicion, con: Con, respuesta: Response):
        try:
            poner_cookie(respuesta, recuperar.cambiar(con, datos.token, datos.clave))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {}

    @app.post("/api/recuperaciones/correo")
    def confirmar_correo(datos: Invitacion, con: Con):
        recuperar.confirmar_correo(con, datos.token)
        return {}

    @app.post("/api/equipos", status_code=201)
    def crear_equipo(datos: EquipoNuevo, con: Con, usuario: Usuario):
        if not usuario["propietario"]:
            raise HTTPException(403, "Solo la persona propietaria del sistema puede crear equipos")
        return {"id": equipos.crear(con, datos.nombre, usuario["id"])}

    @app.get("/api/equipos/{equipo_id}")
    def ver_equipo(equipo_id: UUID, con: Con, usuario: Usuario):
        rol = exigir_equipo(con, usuario, equipo_id)
        equipo = {**equipos.ver(con, equipo_id), "rol": rol}
        if rol != "admin":
            equipo["invitaciones"] = []
        equipo["solicitudes"] = solicitudes.pendientes(con) if rol == "admin" and usuario["propietario"] else []
        return equipo

    @app.patch("/api/equipos/{equipo_id}/miembros/{miembro_id}")
    def cambiar_rol(equipo_id: UUID, miembro_id: UUID, datos: Rol, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id, admin=True)
        equipos.cambiar_miembro(con, equipo_id, miembro_id, datos.rol, usuario["id"])
        return {}

    @app.delete("/api/equipos/{equipo_id}/miembros/{miembro_id}")
    def sacar(equipo_id: UUID, miembro_id: UUID, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id, admin=miembro_id != usuario["id"])  # cualquiera puede salirse
        equipos.cambiar_miembro(con, equipo_id, miembro_id, None, usuario["id"])
        return {}

    @app.post("/api/equipos/{equipo_id}/invitaciones", status_code=201)
    def invitar(equipo_id: UUID, datos: Rol, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id, admin=True)
        return {"token": equipos.invitar(con, equipo_id, datos.rol, usuario["id"]), "dias": equipos.DIAS_INVITACION}

    @app.delete("/api/equipos/{equipo_id}/invitaciones/{invitacion_id}")
    def anular(equipo_id: UUID, invitacion_id: UUID, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id, admin=True)
        equipos.anular_invitacion(con, equipo_id, invitacion_id, usuario["id"])
        return {}

    @app.get("/api/equipos/{equipo_id}/aprendizaje")
    def ver_aprendizaje(equipo_id: UUID, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id)
        return aprender.ver(con, equipo_id)

    @app.post("/api/equipos/{equipo_id}/aprendizaje", status_code=201)
    def decidir(equipo_id: UUID, datos: Decision, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id, admin=True)
        {"adoptar": aprender.adoptar, "descartar": aprender.descartar}[datos.accion](con, equipo_id, datos.huella, usuario["id"])
        return {}

    @app.post("/api/equipos/{equipo_id}/aprendizaje/volver", status_code=201)
    def volver(equipo_id: UUID, datos: Version, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id, admin=True)
        aprender.volver(con, equipo_id, datos.numero, usuario["id"])
        return {}

    @app.get("/api/equipos/{equipo_id}/conocimiento")
    def ver_conocimiento(equipo_id: UUID, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id)
        return conocimiento.ver(con, equipo_id)

    @app.post("/api/equipos/{equipo_id}/conocimiento/archivos", status_code=201)
    def subir_conocimiento(equipo_id: UUID, con: Con, usuario: Usuario, archivo: UploadFile):
        """Un plano eléctrico ya hecho, sin proyecto."""
        exigir_equipo(con, usuario, equipo_id)
        return _recibir(con, usuario, conocimiento.biblioteca(con, equipo_id, usuario["id"]), "electrico_historico", archivo, "Ese plano ya está en la base")

    @app.patch("/api/equipos/{equipo_id}/conocimiento/archivos/{archivo_id}")
    def usar_archivo(equipo_id: UUID, archivo_id: UUID, datos: Usar, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id)
        if not conocimiento.usar_plano(con, equipo_id, archivo_id, datos.usar, usuario["id"]):
            raise HTTPException(404, "No existe")
        return {}

    @app.patch("/api/equipos/{equipo_id}/conocimiento/entregas/{entrega_id}")
    def usar_entrega(equipo_id: UUID, entrega_id: UUID, datos: Usar, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id)
        if not conocimiento.usar_entrega(con, equipo_id, entrega_id, datos.usar, usuario["id"]):
            raise HTTPException(404, "No existe")
        return {}

    @app.put("/api/equipos/{equipo_id}/conocimiento/simbolos")
    def decir_simbolo(equipo_id: UUID, datos: SimboloDicho, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, equipo_id)
        conocimiento.decir_simbolo(con, equipo_id, datos.clave, datos.tipo, usuario["id"])
        return {}

    # El token va en el cuerpo para que no quede en los registros del servidor.
    @app.post("/api/invitaciones/ver")
    def ver_invitacion(datos: Invitacion, con: Con):
        i = equipos.buscar_invitacion(con, datos.token, cfg.invitacion_inicial)
        return {"equipo": i["equipo"], "rol": i["rol"]}

    @app.post("/api/invitaciones/aceptar")
    def aceptar(datos: Aceptar, con: Con, respuesta: Response, sesion: Annotated[str | None, Cookie()] = None):
        invitacion = equipos.buscar_invitacion(con, datos.token, cfg.invitacion_inicial)
        if invitacion["id"] is None and not (datos.cuenta and datos.equipo):
            raise HTTPException(400, "Faltan la cuenta o el nombre del equipo")
        if datos.cuenta:
            c = datos.cuenta
            try:
                usuario_id = usuarios.crear(con, c.usuario, c.nombre, c.clave)
            except ValueError as e:
                raise HTTPException(400, str(e)) from e
            if invitacion["correo"]:  # abrió el enlace que llegó ahí
                con.execute("UPDATE usuarios SET correo = %s WHERE id = %s", [invitacion["correo"], usuario_id])
            poner_cookie(respuesta, usuarios.abrir_sesion(con, usuario_id))
        else:
            usuario_id = usuario_actual(con, sesion)["id"]
        return {"equipo": equipos.aceptar(con, invitacion, usuario_id, datos.equipo and datos.equipo.nombre)}

    @app.get("/api/proyectos")
    def listar(equipo: UUID, con: Con, usuario: Usuario, eliminados: bool = False):
        exigir_equipo(con, usuario, equipo)
        filas = con.execute(
            "SELECT p.id, p.nombre, p.uso, p.creado, EXISTS (SELECT FROM entregas WHERE proyecto_id = p.id AND reabierta IS NULL) AS entregado, s.* FROM proyectos p CROSS JOIN LATERAL ("
            "SELECT count(*) AS archivos, count(*) FILTER (WHERE t.estado IN ('pendiente', 'en_curso') "
            "OR r.estado IN ('pendiente', 'en_curso')) AS analizando, "
            "count(*) FILTER (WHERE t.estado = 'fallido' OR d.calidad IN ('baja', 'media')) AS por_revisar, "
            "(array_agg(d.miniatura ORDER BY a.rol, a.subido) FILTER (WHERE d.miniatura IS NOT NULL))[1] AS miniatura "
            f"FROM archivos a {ULTIMO} WHERE a.proyecto_id = p.id AND a.reemplazado IS NULL) s WHERE p.equipo_id = %s AND p.uso <> 'biblioteca' "
            "AND (p.eliminado IS NOT NULL) = %s ORDER BY coalesce(p.eliminado, p.creado) DESC", [equipo, eliminados]).fetchall()
        return [{**f, "paso": _paso(con, f) if f["uso"] == "operacion" else None} for f in filas]

    def _paso(con: psycopg.Connection, f: dict) -> str:
        """Lo que sigue en una casa por diseñar."""
        if f["entregado"]:
            return "entregado"
        if f["analizando"]:
            return "leyendo"
        if (r := revisiones.ultima(con, f["id"])) is None:
            return "plano"
        if revisiones.aprobacion(con, f["id"], r["proyecto"]) is None:
            return "cuartos"
        return "entregar" if revisiones.aprobacion(con, f["id"], r["proyecto"], revisiones.DISENO) else "instalacion"

    @app.post("/api/proyectos", status_code=201)
    def crear_proyecto(datos: ProyectoNuevo, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, datos.equipo)
        fila = con.execute("INSERT INTO proyectos (equipo_id, nombre, uso, creado_por) VALUES (%s, %s, %s, %s) "
                           "RETURNING id", [datos.equipo, datos.nombre.strip(), datos.uso, usuario["id"]]).fetchone()
        auditar(con, usuario["id"], "proyecto_creado", fila["id"], uso=datos.uso)
        return fila

    @app.get("/api/proyectos/{id_}")
    def ver_proyecto(id_: UUID, con: Con, usuario: Usuario):
        proyecto = exigir_proyecto(con, usuario, id_)
        proyecto["archivos"] = con.execute(
            "SELECT a.id, a.rol, a.nombre_original, a.formato, a.sha256, a.bytes, a.subido, t.estado, t.error, "
            "r.estado AS reconocimiento, r.error AS error_reconocimiento, "
            "d.calidad, d.resultado->>'estado' AS lectura, d.resultado->'hallazgos' AS hallazgos, d.miniatura "
            f"FROM archivos a {ULTIMO} "
            "WHERE a.proyecto_id = %s AND a.reemplazado IS NULL ORDER BY a.subido, a.id", [id_]).fetchall()
        r = revisiones.ultima(con, id_)
        proyecto["recintos"] = r and {
            "revision": r["numero"], "cantidad": len(r["proyecto"].recintos), "archivos": [a.id for a in r["proyecto"].archivos],
            "pendientes": len(revisiones.pendientes(r["proyecto"])),
            "aprobacion": revisiones.aprobacion(con, id_, r["proyecto"])}
        proyecto["requisitos"] = r and {
            "completados": requisitos.completados(r["proyecto"]), "equipos": len(r["proyecto"].requisitos.equipos),
            "pendientes": len(requisitos.pendientes(r["proyecto"]))}
        proyecto["entrega"] = conocimiento.entrega(con, id_)
        proyecto["ubicacion"] = ubicaciones.hay(con, id_)
        proyecto["diseno"] = r and proyecto["uso"] == "operacion" and diseno.resumen(con, id_, r["proyecto"]) or None
        return proyecto

    @app.delete("/api/proyectos/{id_}")
    def eliminar_proyecto(id_: UUID, con: Con, usuario: Usuario):
        """Deja de verse. No se borra nada: se puede recuperar."""
        if exigir_proyecto(con, usuario, id_)["uso"] == "biblioteca":
            raise HTTPException(400, "La base de conocimiento no se puede eliminar")
        conocimiento.exigir_abierto(con, id_)
        con.execute("UPDATE proyectos SET eliminado = now() WHERE id = %s", [id_])
        auditar(con, usuario["id"], "proyecto_eliminado", id_)
        return {}

    @app.post("/api/proyectos/{id_}/recuperacion")
    def recuperar_proyecto(id_: UUID, con: Con, usuario: Usuario):
        if not con.execute("UPDATE proyectos p SET eliminado = NULL FROM miembros m WHERE m.equipo_id = p.equipo_id AND m.usuario_id = %s "
                           "AND p.id = %s AND p.eliminado IS NOT NULL", [usuario["id"], id_]).rowcount:
            raise HTTPException(404, "No existe")
        auditar(con, usuario["id"], "proyecto_recuperado", id_)
        return {}

    @app.post("/api/proyectos/{id_}/reinicio")
    def reiniciar_proyecto(id_: UUID, con: Con, usuario: Usuario):
        """Quita los planos, los cuartos y la instalación. Quedan el nombre, el cajetín, la ubicación y los datos eléctricos."""
        if exigir_proyecto(con, usuario, id_)["uso"] == "biblioteca":
            raise HTTPException(400, "La base de conocimiento no se puede reiniciar")
        conocimiento.exigir_abierto(con, id_)
        archivos = [f["id"] for f in con.execute("SELECT id FROM archivos WHERE proyecto_id = %s AND reemplazado IS NULL", [id_])]
        revisiones.quitar_archivos(con, id_, archivos, usuario["id"])
        auditar(con, usuario["id"], "proyecto_reiniciado", id_, archivos=[str(a) for a in archivos])
        return {}

    @app.get("/api/proyectos/{id_}/recintos")
    def ver_recintos(id_: UUID, con: Con, usuario: Usuario):
        exigir_proyecto(con, usuario, id_)
        r = revisiones.ultima(con, id_)
        if r is None:
            raise HTTPException(404, "Todavía no hay cuartos reconocidos")
        p = r["proyecto"]
        autor = con.execute("SELECT nombre FROM usuarios WHERE id = %s", [r["creada_por"]]).fetchone()
        return {"numero": r["numero"], "sha256": r["sha256"], "creada": r["creada"], "autor": autor and autor["nombre"],
                **p.model_dump(mode="json", include={"niveles", "recintos", "aberturas", "muebles"}),
                "avisos": r["avisos"], "pendientes": revisiones.pendientes(p), "tipos": revisiones.tipos(),
                "exteriores": sorted(cargar().exteriores), "aprobacion": revisiones.aprobacion(con, id_, p),
                "segunda": segunda.ver(con, id_, r) if cfg.hermes_url else None}

    @app.put("/api/proyectos/{id_}/recintos")
    def guardar_recintos(id_: UUID, cambios: Annotated[bytes, Depends(cuerpo)], con: Con, usuario: Usuario):
        exigir_proyecto(con, usuario, id_)
        conocimiento.exigir_abierto(con, id_)
        try:
            c = revisiones.Cambios.desde_json(cambios)
            return {"numero": revisiones.guardar_cambios(con, id_, c, usuario["id"])["numero"]}
        except ValidationError as e:
            raise HTTPException(422, "Los cambios no tienen la forma esperada") from e

    def exigir_operacion(con: psycopg.Connection, usuario: dict, id_: UUID) -> None:
        if exigir_proyecto(con, usuario, id_)["uso"] != "operacion":
            raise HTTPException(400, "Los datos eléctricos son solo de los proyectos nuevos")

    @app.get("/api/proyectos/{id_}/requisitos")
    def ver_requisitos(id_: UUID, con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        r = requisitos.ver(con, id_)
        if r is None:
            raise HTTPException(404, "Primero hay que subir el plano y aprobar los cuartos")
        return r

    @app.put("/api/proyectos/{id_}/requisitos")
    def guardar_requisitos(id_: UUID, cambios: Annotated[bytes, Depends(cuerpo)], con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        conocimiento.exigir_abierto(con, id_)
        try:
            c = requisitos.Cambios.desde_json(cambios)
        except ValidationError as e:
            raise HTTPException(422, "Un dato no tiene la forma o el rango esperado") from e
        return {"numero": requisitos.guardar(con, id_, c, usuario["id"])["numero"]}

    @app.get("/api/proyectos/{id_}/calculo")
    def ver_calculo(id_: UUID, con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        r = calculo.ver(con, id_)
        if r is None:
            raise HTTPException(404, "Primero hay que subir el plano y aprobar los cuartos")
        return r

    @app.get("/api/proyectos/{id_}/memoria")
    def descargar_memoria(id_: UUID, con: Con, usuario: Usuario):
        """Se arma al pedirla, con lo aprobado: así nunca queda una vieja guardada."""
        exigir_operacion(con, usuario, id_)
        r = revisiones.ultima(con, id_)
        aprobada = r and revisiones.aprobacion(con, id_, r["proyecto"], revisiones.DISENO)
        if not aprobada:
            raise HTTPException(404, "La memoria se genera al aprobar la instalación")
        nombre, archivo = exigir_proyecto(con, usuario, id_)["nombre"], io.BytesIO()
        try:
            escribir_memoria(r["proyecto"], archivo, nombre, ubicaciones.ultima(con, id_)[1], aprobada)
        except Desfasada:
            raise HTTPException(409, "Las reglas de cálculo cambiaron después de aprobar esta instalación. Haga un cambio en ella, guárdela y apruébela de nuevo") from None
        auditar(con, usuario["id"], "memoria_descargada", id_, revision=r["numero"])
        archivo_nombre = f"{nombre} - memoria de cálculo BORRADOR rev {r['numero']}.docx"
        return Response(archivo.getvalue(), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(archivo_nombre, safe='')}"})

    @app.get("/api/proyectos/{id_}/ubicacion")
    def ver_ubicacion(id_: UUID, con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        return ubicaciones.ver(con, id_)

    @app.put("/api/proyectos/{id_}/ubicacion")
    def guardar_ubicacion(id_: UUID, datos: Annotated[bytes, Depends(cuerpo)], con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        conocimiento.exigir_abierto(con, id_)
        try:
            u = Ubicacion.desde_json(datos)
        except ValidationError as e:
            raise HTTPException(422, "Un dato de la ubicación es muy largo o no tiene la forma esperada") from e
        ubicaciones.guardar(con, id_, u, usuario["id"])
        return ubicaciones.ver(con, id_)

    @app.get("/api/proyectos/{id_}/diseno")
    def ver_diseno(id_: UUID, con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        r = diseno.ver(con, id_)
        if r is None:
            raise HTTPException(404, "Primero hay que subir el plano y aprobar los cuartos")
        return {**r, "asistente": cfg.hermes_url is not None, "pedidos": pedidos.conversacion(con, id_)}

    @app.post("/api/proyectos/{id_}/pedidos", status_code=202)
    def pedir_cambio(id_: UUID, datos: Pedido, con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        if cfg.hermes_url is None:
            raise HTTPException(404, "El asistente no está activado")
        conocimiento.exigir_abierto(con, id_)
        return pedidos.crear(con, id_, datos.base, datos.texto, usuario["id"])

    @app.get("/api/proyectos/{id_}/pedidos/ultimo")
    def ver_pedido(id_: UUID, con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        return pedidos.ultimo(con, id_)

    @app.post("/api/proyectos/{id_}/pedidos/{pedido_id}/deshacer", status_code=201)
    def deshacer_pedido(id_: UUID, pedido_id: UUID, con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        conocimiento.exigir_abierto(con, id_)
        return {"numero": pedidos.deshacer(con, id_, pedido_id, usuario["id"])["numero"]}

    @app.post("/api/proyectos/{id_}/diseno/propuesta", status_code=201)
    def proponer_diseno(id_: UUID, datos: Propuesta, con: Con, usuario: Usuario):
        """Ubica la instalación desde cero. Reemplaza las correcciones; las revisiones anteriores se conservan."""
        exigir_operacion(con, usuario, id_)
        conocimiento.exigir_abierto(con, id_)
        return {"numero": diseno.proponer_nueva(con, id_, datos.base, usuario["id"])["numero"]}

    @app.post("/api/proyectos/{id_}/diseno/luces", status_code=201)
    def repartir_luces(id_: UUID, datos: Luces, con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        conocimiento.exigir_abierto(con, id_)
        return {"numero": diseno.luces(con, id_, datos.base, datos.nivel_id, datos.circuitos, usuario["id"], datos.unidad)["numero"]}

    @app.post("/api/proyectos/{id_}/diseno/copiar", status_code=201)
    def copiar_apartamento(id_: UUID, datos: Copiar, con: Con, usuario: Usuario):
        """Pone la instalación de un apartamento en los que son iguales."""
        exigir_operacion(con, usuario, id_)
        conocimiento.exigir_abierto(con, id_)
        return {"numero": diseno.copiar(con, id_, datos.base, datos.unidad, usuario["id"])["numero"]}

    @app.put("/api/proyectos/{id_}/diseno")
    def guardar_diseno(id_: UUID, cambios: Annotated[bytes, Depends(cuerpo)], con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        conocimiento.exigir_abierto(con, id_)
        try:
            c = diseno.Cambios.desde_json(cambios)
        except ValidationError as e:
            raise HTTPException(422, "Los cambios no tienen la forma esperada") from e
        return {"numero": diseno.guardar(con, id_, c, usuario["id"])["numero"]}

    @app.get("/api/proyectos/{id_}/recintos/segunda")
    def ver_segunda(id_: UUID, con: Con, usuario: Usuario):
        """Cómo va la segunda revisión de los cuartos, por planta."""
        exigir_proyecto(con, usuario, id_)
        r = revisiones.ultima(con, id_)
        return segunda.ver(con, id_, r) if r and cfg.hermes_url else None

    @app.post("/api/proyectos/{id_}/recintos/segunda", status_code=202)
    def pedir_segunda(id_: UUID, datos: Planta, con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        if cfg.hermes_url is None:
            raise HTTPException(404, "El asistente no está activado")
        conocimiento.exigir_abierto(con, id_)
        segunda.pedir(con, id_, datos.base, datos.nivel_id, usuario["id"])
        return {}

    @app.post("/api/proyectos/{id_}/recintos/segunda/{segunda_id}/descartar", status_code=201)
    def descartar_sugerencia(id_: UUID, segunda_id: UUID, datos: Descartada, con: Con, usuario: Usuario):
        exigir_operacion(con, usuario, id_)
        segunda.descartar(con, id_, segunda_id, datos.sugerencia, usuario["id"])
        return {}

    @app.post("/api/proyectos/{id_}/recintos/formas")
    def calcular_formas(id_: UUID, datos: Formas, con: Con, usuario: Usuario):
        """Une o divide formas. No guarda nada."""
        exigir_proyecto(con, usuario, id_)
        partes = [revisiones.forma(p) for p in datos.poligonos]
        return revisiones.dividir(partes[0], datos.corte) if datos.corte else revisiones.unir(partes)

    @app.post("/api/proyectos/{id_}/aprobaciones", status_code=201)
    def aprobar(id_: UUID, datos: Aprobacion, usuario: Usuario):
        with pool.connection() as con:  # propia, como al entrar: cuenta la clave equivocada
            if exigir_equipo(con, usuario, exigir_proyecto(con, usuario, id_)["equipo_id"]) != "admin":
                raise HTTPException(403, "Solo quien administra el equipo puede aprobar")
            try:
                error = None if usuarios.verificar(con, usuario["usuario"], datos.clave) else (400, "La clave no es correcta")
            except usuarios.Bloqueado:
                error = 429, f"Demasiados intentos. Espere {usuarios.MINUTOS_BLOQUEO} minutos"
        if error:
            raise HTTPException(*error)
        with pool.connection() as con:
            conocimiento.exigir_abierto(con, id_)
            if datos.etapa == "diseno":
                diseno.aprobar(con, id_, datos.sha256, usuario["id"], datos.especial)
            else:
                revisiones.aprobar(con, id_, datos.sha256, usuario["id"])
                if exigir_proyecto(con, usuario, id_)["uso"] == "operacion":
                    diseno.proponer_sola(con, id_, usuario["id"])
        return {}

    @app.post("/api/proyectos/{id_}/entrega", status_code=201)
    def entregar(id_: UUID, datos: Entrega, con: Con, usuario: Usuario):
        """Cierra el proyecto y lo pasa a la base de conocimiento."""
        exigir_operacion(con, usuario, id_)
        exigir_equipo(con, usuario, exigir_proyecto(con, usuario, id_)["equipo_id"], admin=True)
        conocimiento.entregar(con, id_, datos.archivo, usuario["id"])
        return {}

    @app.delete("/api/proyectos/{id_}/entrega")
    def reabrir(id_: UUID, con: Con, usuario: Usuario):
        exigir_equipo(con, usuario, exigir_proyecto(con, usuario, id_)["equipo_id"], admin=True)
        conocimiento.reabrir(con, id_, usuario["id"])
        return {}

    @app.post("/api/proyectos/{id_}/archivos", status_code=201)
    def subir(id_: UUID, con: Con, usuario: Usuario, archivo: UploadFile,
              rol: Annotated[Literal["arquitectonico", "electrico_historico", "entregado"], Form()]):
        proyecto = exigir_proyecto(con, usuario, id_)
        conocimiento.exigir_abierto(con, id_)
        if rol == "electrico_historico" and proyecto["uso"] == "operacion":
            raise HTTPException(400, "Un proyecto nuevo solo lleva planos arquitectónicos")
        if rol == "entregado":
            exigir_operacion(con, usuario, id_)
            conocimiento.puede_llevar_final(con, id_)
        return _recibir(con, usuario, id_, rol, archivo, "Ese archivo ya está en el proyecto")

    @app.post("/api/archivos/{id_}/cambio/archivos", status_code=201)
    def cambiar_plano(id_: UUID, con: Con, usuario: Usuario, archivo: UploadFile):
        """Sube la versión corregida de un plano, que ocupa el lugar de la anterior."""
        a = exigir_archivo(con, usuario, id_)
        conocimiento.exigir_abierto(con, a["proyecto_id"])
        a = exigir_archivo(con, usuario, id_)  # ya con el proyecto bloqueado
        if a["reemplazado"] or a["rol"] == "entregado":
            raise HTTPException(409, "Ese plano ya no está en el proyecto. Recargue la página")
        nuevo = _recibir(con, usuario, a["proyecto_id"], a["rol"], archivo, "Ese archivo es igual a uno que ya está en el proyecto")
        revisiones.quitar_archivos(con, a["proyecto_id"], [id_], usuario["id"])
        auditar(con, usuario["id"], "plano_cambiado", nuevo["id"], anterior=str(id_))
        return nuevo

    def _recibir(con: psycopg.Connection, usuario: dict, proyecto_id, rol: str, archivo: UploadFile, repetido: str) -> dict:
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
            [proyecto_id, rol, nombre, formato, sha, total, usuario["id"]]).fetchone()
        if fila is None and rol == "entregado":  # el mismo final otra vez, después de reabrir
            return con.execute("SELECT id FROM archivos WHERE proyecto_id = %s AND rol = %s AND sha256 = %s AND reemplazado IS NULL", [proyecto_id, rol, sha]).fetchone()
        if fila is None:
            raise HTTPException(409, repetido)
        trabajos.encolar(con, fila["id"])
        auditar(con, usuario["id"], "archivo_subido", fila["id"], sha256=sha)
        return fila

    @app.get("/api/archivos/{id_}/diagnostico")
    def ver_diagnostico(id_: UUID, con: Con, usuario: Usuario):
        exigir_archivo(con, usuario, id_)
        return ultimo_diagnostico(con, id_)["resultado"]

    @app.get("/api/archivos/{id_}/dibujo")
    def ver_dibujo(id_: UUID, con: Con, usuario: Usuario):
        exigir_archivo(con, usuario, id_)
        sha = ultimo_diagnostico(con, id_)["dibujo_sha256"]
        if sha is None:
            raise HTTPException(404, "Este archivo no tiene vista previa")
        contenido = cfg.almacen.abrir(sha)
        return StreamingResponse(iter(lambda: contenido.read(1024 * 256), b""), media_type="application/json",
                                 headers={"Content-Encoding": "gzip"})

    @app.post("/api/archivos/{id_}/diagnostico", status_code=202)
    def repetir(id_: UUID, con: Con, usuario: Usuario):
        exigir_archivo(con, usuario, id_)
        if not trabajos.encolar(con, id_):
            raise HTTPException(409, "El archivo es reservado o ya se está analizando")
        auditar(con, usuario["id"], "diagnostico_repetido", id_)
        return {}

    @app.post("/api/archivos/{id_}/reconocimiento", status_code=202)
    def reconocer(id_: UUID, datos: Reconocimiento, con: Con, usuario: Usuario):
        """Vuelve a leer los recintos. Reemplaza las correcciones de ese archivo; las revisiones anteriores se conservan."""
        conocimiento.exigir_abierto(con, exigir_archivo(con, usuario, id_)["proyecto_id"])
        if not trabajos.encolar_reconocimiento(con, id_, datos.metros_por_unidad, datos.todas):
            raise HTTPException(409, "Este archivo no se puede reconocer o ya se está procesando")
        auditar(con, usuario["id"], "reconocimiento_pedido", id_, metros_por_unidad=datos.metros_por_unidad, todas=datos.todas)
        return {}

    @app.get("/api/archivos/{id_}/control")
    def descargar_control(id_: UUID, con: Con, usuario: Usuario):
        return _salida(con, exigir_archivo(con, usuario, id_), "control", "control", "El plano de control se genera al aprobar los recintos")

    @app.get("/api/archivos/{id_}/electrico")
    def descargar_electrico(id_: UUID, con: Con, usuario: Usuario):
        return _salida(con, exigir_archivo(con, usuario, id_), "electrico", "eléctrico BORRADOR", "El plano eléctrico se genera al aprobar la instalación")

    def _salida(con: psycopg.Connection, a: dict, tipo: str, rotulo: str, falta: str) -> StreamingResponse:
        fila = con.execute("SELECT s.sha256, r.numero FROM salidas s JOIN revisiones r ON r.id = s.revision_id "
                           "WHERE s.archivo_id = %s AND s.tipo = %s ORDER BY s.id DESC LIMIT 1", [a["id"], tipo]).fetchone()
        if fila is None:
            raise HTTPException(404, falta)
        contenido = cfg.almacen.abrir(fila["sha256"])
        nombre = f"{Path(a['nombre_original']).stem} - {rotulo} rev {fila['numero']}.dxf"
        return StreamingResponse(iter(lambda: contenido.read(1024 * 256), b""), media_type="application/octet-stream",
                                 headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nombre, safe='')}"})

    @app.get("/api/archivos/{id_}/original")
    def descargar(id_: UUID, con: Con, usuario: Usuario):
        a = exigir_archivo(con, usuario, id_)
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
