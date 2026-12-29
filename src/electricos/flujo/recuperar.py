"""Recuperar la clave con un enlace de un solo uso. Nadie más que la persona dueña del correo lo recibe."""
import re
import secrets
import sys

import psycopg

from electricos.config import Config
from electricos.flujo import correo, usuarios
from electricos.flujo.base import auditar
from electricos.flujo.equipos import NoSePuede

HORAS, HORAS_PROPIETARIO, POR_HORA = 1, 24, 3
CADUCO = "Este enlace ya se usó o venció. Pida uno nuevo."


def _crear(con: psycopg.Connection, usuario_id, direccion: str | None = None) -> str | None:
    """El token, o None si ya se enviaron muchos."""
    con.execute("SELECT 1 FROM usuarios WHERE id = %s FOR UPDATE", [usuario_id])  # dos pedidos a la vez, en fila
    recientes = con.execute("SELECT count(*) AS n FROM recuperaciones WHERE usuario_id = %s "
                            "AND (correo IS NULL) = %s AND creada > now() - interval '1 hour'",
                            [usuario_id, direccion is None]).fetchone()["n"]
    if recientes >= POR_HORA:
        return None
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO recuperaciones (token_hash, usuario_id, correo, vence) "
                "VALUES (%s, %s, %s, now() + make_interval(hours => %s))",
                [usuarios.hash_token(token), usuario_id, direccion, HORAS])
    return token


def enlace_propietario(con: psycopg.Connection, token: str) -> bool:
    """El que se configura en el servidor. Desplegar otra vez no lo renueva."""
    if len(token) < 32:
        raise SystemExit("ELECTRICOS_RECUPERAR_PROPIETARIO necesita al menos 32 caracteres al azar")
    fila = con.execute("INSERT INTO recuperaciones (token_hash, usuario_id, vence) "
                       "SELECT %s, id, now() + make_interval(hours => %s) FROM usuarios WHERE propietario AND activo "
                       "ON CONFLICT DO NOTHING RETURNING usuario_id",
                       [usuarios.hash_token(token), HORAS_PROPIETARIO]).fetchone()
    if fila:
        auditar(con, None, "recuperacion_creada", fila["usuario_id"], origen="servidor")
    return fila is not None


def pedir(pool, cfg: Config, quien: str) -> None:
    """Corre después de responder: ni la respuesta ni la demora dicen si la cuenta existe."""
    quien = quien.strip().lower()
    try:
        with pool.connection() as con:
            cuentas = con.execute("SELECT id, usuario, nombre, correo FROM usuarios WHERE activo AND correo IS NOT NULL "
                                  "AND (usuario = %s OR correo = %s)", [quien, quien]).fetchall()
            envios = []
            for c in cuentas:
                if token := _crear(con, c["id"]):
                    auditar(con, None, "recuperacion_creada", c["id"], origen="correo")
                    envios.append((c, token))
        for c, token in envios:
            correo.enviar(cfg, c["correo"], "Recuperar la clave de Eléctricos",
                          f"Hola, {c['nombre']}:\n\nPara elegir una clave nueva, abra este enlace. Vence en una hora.\n\n"
                          f"{cfg.url}/#/recuperar/{token}\n\nSu usuario es: {c['usuario']}\n\n"
                          "Si usted no lo pidió, no haga nada. Su clave sigue igual.")
    except (OSError, psycopg.Error) as e:
        print(f"No se pudo enviar la recuperación: {type(e).__name__}", file=sys.stderr, flush=True)


def ver(con: psycopg.Connection, token: str) -> dict:
    fila = con.execute("SELECT u.usuario, u.nombre FROM recuperaciones r JOIN usuarios u ON u.id = r.usuario_id "
                       "WHERE r.token_hash = %s AND r.correo IS NULL AND r.usada IS NULL AND r.vence > now() AND u.activo",
                       [usuarios.hash_token(token)]).fetchone()
    if fila is None:
        raise NoSePuede(CADUCO)
    return fila


def _gastar(con: psycopg.Connection, token: str, de_correo: bool) -> dict:
    fila = con.execute("UPDATE recuperaciones r SET usada = now() FROM usuarios u WHERE u.id = r.usuario_id AND u.activo "
                       "AND r.token_hash = %s AND (r.correo IS NOT NULL) = %s AND r.usada IS NULL AND r.vence > now() "
                       "RETURNING r.usuario_id, r.correo, u.usuario", [usuarios.hash_token(token), de_correo]).fetchone()
    if fila is None:
        raise NoSePuede(CADUCO)
    # Los demás enlaces de la cuenta dejan de servir.
    con.execute("UPDATE recuperaciones SET usada = now() WHERE usuario_id = %s AND usada IS NULL", [fila["usuario_id"]])
    return fila


def cambiar(con: psycopg.Connection, token: str, nueva: str) -> str:
    """Pone la clave nueva, cierra las sesiones abiertas y devuelve una sesión."""
    fila = _gastar(con, token, de_correo=False)
    usuarios.reponer_clave(con, fila["usuario"], nueva)
    con.execute("DELETE FROM intentos_fallidos WHERE usuario = %s", [fila["usuario"]])
    return usuarios.abrir_sesion(con, fila["usuario_id"])


def pedir_correo(con: psycopg.Connection, usuario: dict, direccion: str) -> tuple[str, str]:
    """(dirección, token) para confirmarla. El correo anterior sigue valiendo hasta entonces."""
    direccion = direccion.strip().lower()
    if not re.fullmatch(r"[^\s@<>,;\"]+@[^\s@<>,;\"]+\.[^\s@<>,;\"]+", direccion):
        raise ValueError("Ese correo no parece correcto")
    token = _crear(con, usuario["id"], direccion)
    if token is None:
        raise NoSePuede("Ya se enviaron varios correos. Espere una hora")
    return direccion, token


def enviar_confirmacion(cfg: Config, direccion: str, token: str) -> None:
    correo.enviar(cfg, direccion, "Confirme su correo en Eléctricos",
                  "Abra este enlace para confirmar su correo. Vence en una hora.\n\n"
                  f"{cfg.url}/#/correo/{token}\n\nSi usted no lo pidió, no haga nada.")


def confirmar_correo(con: psycopg.Connection, token: str) -> None:
    fila = _gastar(con, token, de_correo=True)
    con.execute("UPDATE usuarios SET correo = %s WHERE id = %s", [fila["correo"], fila["usuario_id"]])
    auditar(con, fila["usuario_id"], "correo_confirmado", fila["usuario_id"])
