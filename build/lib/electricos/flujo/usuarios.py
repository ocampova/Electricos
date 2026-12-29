"""Usuarios y sesiones. Las cuentas se crean por CLI: no hay registro público."""
import hashlib
import secrets

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from electricos.flujo.base import auditar

HORAS_SESION = 12
MAX_FALLOS, MINUTOS_BLOQUEO = 10, 15
LARGO_MINIMO = 12

_hasher = PasswordHasher()
# Se verifica aunque el usuario no exista, para que la demora no revele qué cuentas hay.
_HASH_FALSO = _hasher.hash(secrets.token_hex(16))


class Bloqueado(Exception):
    pass


def crear(con: psycopg.Connection, usuario: str, nombre: str, clave: str) -> str:
    if len(clave) < LARGO_MINIMO:
        raise ValueError(f"La clave necesita al menos {LARGO_MINIMO} caracteres")
    fila = con.execute("INSERT INTO usuarios (usuario, nombre, clave_hash) VALUES (%s, %s, %s) RETURNING id",
                       [usuario.strip().lower(), nombre.strip(), _hasher.hash(clave)]).fetchone()
    auditar(con, None, "usuario_creado", fila["id"])
    return fila["id"]


def _hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def entrar(con: psycopg.Connection, usuario: str, clave: str) -> str | None:
    """Devuelve el token de sesión, o None si los datos no son correctos."""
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
    token = secrets.token_urlsafe(32)
    con.execute("DELETE FROM intentos_fallidos WHERE usuario = %s", [usuario])
    con.execute("DELETE FROM sesiones WHERE vence < now()")
    con.execute("INSERT INTO sesiones VALUES (%s, %s, now() + make_interval(hours => %s))",
                [_hash_token(token), fila["id"], HORAS_SESION])
    auditar(con, fila["id"], "entrada")
    return token


def de_sesion(con: psycopg.Connection, token: str) -> dict | None:
    return con.execute("SELECT u.id, u.usuario, u.nombre FROM sesiones s JOIN usuarios u ON u.id = s.usuario_id "
                       "WHERE s.token_hash = %s AND s.vence > now() AND u.activo", [_hash_token(token)]).fetchone()


def salir(con: psycopg.Connection, token: str) -> None:
    con.execute("DELETE FROM sesiones WHERE token_hash = %s", [_hash_token(token)])
