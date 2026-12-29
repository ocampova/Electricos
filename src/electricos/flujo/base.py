"""Conexión a Postgres, migraciones y auditoría."""
import re
import sys
import time
from importlib.resources import files

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


# Si la base se reinicia o se mueve, la conexión falla en segundos en vez de quedar esperando.
CONEXION = {"row_factory": dict_row, "connect_timeout": 10, "keepalives_idle": 30, "keepalives_interval": 10,
            "keepalives_count": 3, "tcp_user_timeout": 60_000}
ESPERA_BASE_S = 90


def conectar(url: str) -> psycopg.Connection:
    return psycopg.connect(url, **CONEXION)


def esperar_base(url: str) -> None:
    """Espera a que la base acepte conexiones, por ejemplo si está arrancando."""
    limite = time.monotonic() + ESPERA_BASE_S
    while True:
        try:
            conectar(url).close()
            return
        except psycopg.OperationalError as e:
            if time.monotonic() > limite:
                raise
            print(f"Esperando la base de datos: {type(e).__name__}", file=sys.stderr)
            time.sleep(2)


def migrar(url: str) -> list[str]:
    """Aplica en orden las migraciones que falten y devuelve sus nombres."""
    aplicadas = []
    with conectar(url) as con:
        if (codificacion := con.info.parameter_status("server_encoding")) != "UTF8":
            raise SystemExit(f"La base de datos debe usar UTF8, no {codificacion}")
        con.execute("SELECT pg_advisory_xact_lock(727001)")  # dos despliegues a la vez no chocan
        con.execute("CREATE TABLE IF NOT EXISTS migraciones "
                    "(nombre text PRIMARY KEY, aplicada timestamptz NOT NULL DEFAULT now())")
        hechas = {f["nombre"] for f in con.execute("SELECT nombre FROM migraciones")}
        carpeta = files("electricos.flujo") / "migraciones"
        for archivo in sorted(carpeta.iterdir(), key=lambda a: a.name):
            if re.fullmatch(r"\d{3}_\w+\.sql", archivo.name) and archivo.name not in hechas:
                con.execute(archivo.read_text(encoding="utf-8"))
                con.execute("INSERT INTO migraciones (nombre) VALUES (%s)", [archivo.name])
                aplicadas.append(archivo.name)
    return aplicadas


def dar_clave_worker(url: str, clave: str) -> None:
    """El worker entra con su propio rol: aunque lo engañe un archivo, no ve cuentas ni puede aprobar."""
    if len(clave) < 24:
        raise SystemExit("ELECTRICOS_CLAVE_WORKER necesita al menos 24 caracteres")
    with conectar(url) as con:
        con.execute(sql.SQL("ALTER ROLE electricos_worker LOGIN PASSWORD {}").format(sql.Literal(clave)))


def auditar(con: psycopg.Connection, usuario_id, accion: str, objeto=None, **detalle) -> None:
    con.execute("INSERT INTO auditoria (usuario_id, accion, objeto, detalle) VALUES (%s, %s, %s, %s)",
                [usuario_id, accion, str(objeto) if objeto else None, Jsonb(detalle)])
