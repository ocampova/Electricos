"""Usuarios y sesiones. Una cuenta se crea con una invitación o por CLI: no hay registro público."""
import hashlib
import re
import secrets

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from electricos.flujo.base import auditar

HORAS_SESION = 12
MAX_FALLOS, MINUTOS_BLOQUEO = 10, 15
LARGO_MINIMO = 12
# Dónde escribirle a una cuenta: su correo confirmado o, si no tiene, el usuario cuando es un correo.
DIRECCION = r"COALESCE(correo, CASE WHEN usuario ~ '^[^\s@<>,;\"]+@[^\s@<>,;\"]+\.[^\s@<>,;\"]+$' THEN usuario END)"

_hasher = PasswordHasher()
# Se verifica aunque el usuario no exista, para que la demora no revele qué cuentas hay.
_HASH_FALSO = _hasher.hash(secrets.token_hex(16))


class Bloqueado(Exception):
    pass


def hay(con: psycopg.Connection) -> bool:
    return con.execute("SELECT EXISTS (SELECT FROM usuarios) AS hay").fetchone()["hay"]


def _hash_clave(clave: str) -> str:
    if len(clave) < LARGO_MINIMO:
        raise ValueError(f"La clave necesita al menos {LARGO_MINIMO} caracteres")
    return _hasher.hash(clave)


def crear(con: psycopg.Connection, usuario: str, nombre: str, clave: str) -> str:
    """La primera cuenta es la propietaria: puede crear equipos."""
    usuario, nombre = usuario.strip().lower(), nombre.strip()
    if not usuario or not nombre:
        raise ValueError("Faltan el usuario o el nombre")
    fila = con.execute("INSERT INTO usuarios (usuario, nombre, clave_hash, propietario) "
                       "VALUES (%s, %s, %s, NOT EXISTS (SELECT FROM usuarios)) ON CONFLICT DO NOTHING RETURNING id",
                       [usuario, nombre, _hash_clave(clave)]).fetchone()
    if fila is None:
        raise ValueError("Ese usuario ya existe. Elija otro")
    auditar(con, None, "usuario_creado", fila["id"])
    return fila["id"]


def limpiar_correo(direccion: str) -> str:
    direccion = direccion.strip().lower()
    if not re.fullmatch(r"[^\s@<>,;\"]+@[^\s@<>,;\"]+\.[^\s@<>,;\"]+", direccion):
        raise ValueError("Ese correo no parece correcto")
    return direccion


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def verificar(con: psycopg.Connection, usuario: str, clave: str) -> str | None:
    """El id de la cuenta, o None. Cuenta los fallos: hay que confirmar la transacción aunque falle."""
    usuario = usuario.strip().lower()
    con.execute("DELETE FROM intentos_fallidos WHERE cuando < now() - make_interval(mins => %s)", [MINUTOS_BLOQUEO])
    fallos = con.execute("SELECT count(*) AS n FROM intentos_fallidos WHERE usuario = %s", [usuario]).fetchone()["n"]
    if fallos >= MAX_FALLOS:
        raise Bloqueado
    fila = con.execute("SELECT id, clave_hash, activo FROM usuarios WHERE usuario = %s", [usuario]).fetchone()
    try:
        _hasher.verify(fila["clave_hash"] if fila else _HASH_FALSO, clave)
        valido = bool(fila and fila["activo"])
    except (VerificationError, InvalidHashError):
        valido = False
    if not valido:
        con.execute("INSERT INTO intentos_fallidos (usuario) VALUES (%s)", [usuario])
        return None
    con.execute("DELETE FROM intentos_fallidos WHERE usuario = %s", [usuario])
    return fila["id"]


def entrar(con: psycopg.Connection, usuario: str, clave: str) -> str | None:
    """Devuelve el token de sesión, o None si los datos no son correctos."""
    id_ = verificar(con, usuario, clave)
    return id_ and abrir_sesion(con, id_)


def abrir_sesion(con: psycopg.Connection, usuario_id) -> str:
    token = secrets.token_urlsafe(32)
    con.execute("DELETE FROM sesiones WHERE vence < now()")
    con.execute("INSERT INTO sesiones VALUES (%s, %s, now() + make_interval(hours => %s))",
                [hash_token(token), usuario_id, HORAS_SESION])
    auditar(con, usuario_id, "entrada")
    return token


def cambiar_clave(con: psycopg.Connection, usuario: str, actual: str, nueva: str, token: str) -> bool:
    """False si la clave actual no es correcta. Cierra las demás sesiones de la cuenta."""
    clave_hash = _hash_clave(nueva)
    id_ = verificar(con, usuario, actual)
    if id_ is None:
        return False
    con.execute("UPDATE usuarios SET clave_hash = %s WHERE id = %s", [clave_hash, id_])
    con.execute("DELETE FROM sesiones WHERE usuario_id = %s AND token_hash <> %s", [id_, hash_token(token)])
    con.execute("UPDATE recuperaciones SET usada = now() WHERE usuario_id = %s AND usada IS NULL", [id_])
    auditar(con, id_, "clave_cambiada", id_)
    return True


def reponer_clave(con: psycopg.Connection, usuario: str, nueva: str) -> None:
    """Para quien olvidó la clave. Solo por CLI o con un enlace propio: quien la repone podría entrar como esa persona."""
    fila = con.execute("UPDATE usuarios SET clave_hash = %s WHERE usuario = %s RETURNING id",
                       [_hash_clave(nueva), usuario.strip().lower()]).fetchone()
    if fila is None:
        raise ValueError("No existe ese usuario")
    con.execute("DELETE FROM sesiones WHERE usuario_id = %s", [fila["id"]])
    auditar(con, None, "clave_repuesta", fila["id"])


def de_sesion(con: psycopg.Connection, token: str) -> dict | None:
    return con.execute(f"SELECT u.id, u.usuario, u.nombre, u.propietario, {DIRECCION} AS correo FROM sesiones s JOIN usuarios u ON u.id = s.usuario_id "
                       "WHERE s.token_hash = %s AND s.vence > now() AND u.activo", [hash_token(token)]).fetchone()


def salir(con: psycopg.Connection, token: str) -> None:
    con.execute("DELETE FROM sesiones WHERE token_hash = %s", [hash_token(token)])
