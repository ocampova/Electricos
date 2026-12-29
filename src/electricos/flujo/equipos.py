"""Equipos, miembros e invitaciones. Los proyectos de un equipo solo los ven sus miembros."""
import hmac
import secrets

import psycopg

from electricos.flujo import usuarios
from electricos.flujo.base import auditar

DIAS_INVITACION = 7


class NoSePuede(Exception):
    """El mensaje se muestra al usuario."""


def crear(con: psycopg.Connection, nombre: str, admin_id) -> str:
    fila = con.execute("INSERT INTO equipos (nombre) VALUES (%s) ON CONFLICT DO NOTHING RETURNING id",
                       [nombre.strip()]).fetchone()
    if fila is None:
        raise NoSePuede("Ya hay un equipo con ese nombre")
    con.execute("INSERT INTO miembros (usuario_id, equipo_id, rol) VALUES (%s, %s, 'admin')", [admin_id, fila["id"]])
    auditar(con, admin_id, "equipo_creado", fila["id"])
    return fila["id"]


def de_usuario(con: psycopg.Connection, usuario_id) -> list[dict]:
    return con.execute("SELECT e.id, e.nombre, m.rol FROM miembros m JOIN equipos e ON e.id = m.equipo_id "
                       "WHERE m.usuario_id = %s ORDER BY lower(e.nombre)", [usuario_id]).fetchall()


def rol(con: psycopg.Connection, equipo_id, usuario_id) -> str | None:
    fila = con.execute("SELECT rol FROM miembros WHERE equipo_id = %s AND usuario_id = %s",
                       [equipo_id, usuario_id]).fetchone()
    return fila and fila["rol"]


def ver(con: psycopg.Connection, equipo_id) -> dict:
    equipo = con.execute("SELECT id, nombre FROM equipos WHERE id = %s", [equipo_id]).fetchone()
    equipo["miembros"] = con.execute(
        "SELECT u.id, u.usuario, u.nombre, m.rol FROM miembros m JOIN usuarios u ON u.id = m.usuario_id "
        "WHERE m.equipo_id = %s ORDER BY m.rol, lower(u.nombre)", [equipo_id]).fetchall()
    equipo["invitaciones"] = con.execute(
        "SELECT i.id, i.rol, i.vence, u.nombre AS creada_por FROM invitaciones i JOIN usuarios u ON u.id = i.creada_por "
        "WHERE i.equipo_id = %s AND i.usada_por IS NULL AND i.vence > now() ORDER BY i.creada", [equipo_id]).fetchall()
    return equipo


def cambiar_miembro(con: psycopg.Connection, equipo_id, usuario_id, nuevo_rol: str | None, quien) -> None:
    """Cambia el rol, o saca a la persona si `nuevo_rol` es None. Siempre queda un administrador."""
    con.execute("SELECT 1 FROM equipos WHERE id = %s FOR UPDATE", [equipo_id])  # dos cambios a la vez, en fila
    actual = rol(con, equipo_id, usuario_id)
    if actual is None:
        raise NoSePuede("Esa persona ya no está en el equipo")
    if actual == nuevo_rol:
        return
    if actual == "admin":
        otros = con.execute("SELECT count(*) AS n FROM miembros WHERE equipo_id = %s AND rol = 'admin' "
                            "AND usuario_id <> %s", [equipo_id, usuario_id]).fetchone()["n"]
        if not otros:
            raise NoSePuede("El equipo necesita al menos un administrador")
        # Quien deja de administrar no conserva enlaces para volver a entrar.
        con.execute("DELETE FROM invitaciones WHERE equipo_id = %s AND creada_por = %s AND usada_por IS NULL",
                    [equipo_id, usuario_id])
    if nuevo_rol is None:
        con.execute("DELETE FROM miembros WHERE equipo_id = %s AND usuario_id = %s", [equipo_id, usuario_id])
    else:
        con.execute("UPDATE miembros SET rol = %s WHERE equipo_id = %s AND usuario_id = %s",
                    [nuevo_rol, equipo_id, usuario_id])
    auditar(con, quien, "miembro_cambiado", equipo_id, miembro=str(usuario_id), rol=nuevo_rol)


def invitar(con: psycopg.Connection, equipo_id, rol_: str, quien, correo: str | None = None) -> str:
    """Devuelve el token del enlace. Solo se guarda su huella: no se puede volver a mostrar."""
    token = secrets.token_urlsafe(32)
    fila = con.execute("INSERT INTO invitaciones (equipo_id, rol, token_hash, creada_por, correo, vence) "
                       "VALUES (%s, %s, %s, %s, %s, now() + make_interval(days => %s)) RETURNING id",
                       [equipo_id, rol_, usuarios.hash_token(token), quien, correo, DIAS_INVITACION]).fetchone()
    auditar(con, quien, "invitacion_creada", equipo_id, invitacion=str(fila["id"]), rol=rol_)
    return token


def anular_invitacion(con: psycopg.Connection, equipo_id, invitacion_id, quien) -> None:
    if con.execute("DELETE FROM invitaciones WHERE id = %s AND equipo_id = %s AND usada_por IS NULL",
                   [invitacion_id, equipo_id]).rowcount:
        auditar(con, quien, "invitacion_anulada", equipo_id, invitacion=str(invitacion_id))


def buscar_invitacion(con: psycopg.Connection, token: str, inicial: str | None) -> dict:
    """La invitación vigente. La inicial viene de la configuración y solo sirve mientras no haya cuentas."""
    if inicial and hmac.compare_digest(token.encode(), inicial.encode()):
        con.execute("SELECT pg_advisory_xact_lock(727002)")
        if not usuarios.hay(con):
            return {"id": None, "equipo_id": None, "equipo": None, "rol": "admin", "correo": None}
    fila = con.execute("SELECT i.id, i.equipo_id, i.rol, i.correo, e.nombre AS equipo FROM invitaciones i "
                       "JOIN equipos e ON e.id = i.equipo_id WHERE i.token_hash = %s AND i.usada_por IS NULL "
                       "AND i.vence > now() FOR UPDATE OF i", [usuarios.hash_token(token)]).fetchone()
    if fila is None:
        raise NoSePuede("Esta invitación ya se usó o venció. Pida una nueva a quien administra el equipo.")
    return fila


def aceptar(con: psycopg.Connection, invitacion: dict, usuario_id, equipo_nuevo: str | None = None) -> str:
    """Une la cuenta al equipo y gasta la invitación."""
    if invitacion["id"] is None:
        return crear(con, equipo_nuevo or "", usuario_id)
    equipo_id = invitacion["equipo_id"]
    if not con.execute("INSERT INTO miembros (usuario_id, equipo_id, rol) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                       [usuario_id, equipo_id, invitacion["rol"]]).rowcount:
        raise NoSePuede("Usted ya está en este equipo")
    con.execute("UPDATE invitaciones SET usada_por = %s WHERE id = %s", [usuario_id, invitacion["id"]])
    auditar(con, usuario_id, "invitacion_aceptada", equipo_id, invitacion=str(invitacion["id"]))
    return equipo_id
