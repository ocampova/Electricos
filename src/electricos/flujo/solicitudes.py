"""Pedir una cuenta. No la crea: avisa a la persona propietaria, que invita o descarta."""
import sys

import psycopg

from electricos.config import Config
from electricos.flujo import correo, equipos, usuarios
from electricos.flujo.base import auditar

MAX_PENDIENTES, AVISOS_POR_DIA = 50, 10


def pedir(pool, cfg: Config, nombre: str, direccion: str) -> None:
    """Corre después de responder: la respuesta no dice si ese correo ya tiene cuenta."""
    try:
        with pool.connection() as con:
            con.execute("SELECT pg_advisory_xact_lock(727003)")
            n = con.execute("SELECT count(*) FILTER (WHERE decidida IS NULL) AS pendientes, "
                            "count(*) FILTER (WHERE creada > now() - interval '1 day') AS hoy FROM solicitudes").fetchone()
            if n["pendientes"] >= MAX_PENDIENTES:
                return
            if not con.execute("INSERT INTO solicitudes (nombre, correo) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                               [" ".join(nombre.split()), direccion]).rowcount:
                return
            avisar = [] if n["hoy"] >= AVISOS_POR_DIA else con.execute(
                f"SELECT {usuarios.DIRECCION} AS correo FROM usuarios WHERE propietario AND activo").fetchall()
        for a in avisar:
            if a["correo"]:
                correo.enviar(cfg, a["correo"], "Alguien pide una cuenta en Eléctricos",
                              f"Entre a Eléctricos y abra Equipo para ver quién es y decidir.\n\n{cfg.url}/\n")
    except (OSError, psycopg.Error) as e:
        print(f"No se pudo avisar de la solicitud: {type(e).__name__}", file=sys.stderr, flush=True)


def pendientes(con: psycopg.Connection) -> list[dict]:
    return con.execute("SELECT id, nombre, correo, creada FROM solicitudes WHERE decidida IS NULL ORDER BY creada").fetchall()


def decidir(con: psycopg.Connection, cfg: Config, solicitud_id, equipo_id, invitar: bool, quien) -> None:
    fila = con.execute("UPDATE solicitudes SET decidida = now() WHERE id = %s AND decidida IS NULL RETURNING nombre, correo",
                       [solicitud_id]).fetchone()
    if fila is None:
        raise equipos.NoSePuede("Esta solicitud ya se atendió")
    auditar(con, quien, "solicitud_invitada" if invitar else "solicitud_descartada", equipo_id, solicitud=str(solicitud_id))
    if invitar:
        token = equipos.invitar(con, equipo_id, "miembro", quien, fila["correo"])
        # Antes de confirmar la transacción: si el envío falla, la solicitud sigue pendiente.
        correo.enviar(cfg, fila["correo"], "Su cuenta de Eléctricos",
                      f"Hola, {fila['nombre']}:\n\nPara crear su cuenta, abra este enlace. Sirve una vez y vence en "
                      f"{equipos.DIAS_INVITACION} días.\n\n{cfg.url}/#/invitacion/{token}")
