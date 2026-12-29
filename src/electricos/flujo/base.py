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


def _migraciones() -> list:
    carpeta = files("electricos.flujo") / "migraciones"
    return sorted((a for a in carpeta.iterdir() if re.fullmatch(r"\d{3}_\w+\.sql", a.name)), key=lambda a: a.name)


def esperar_base(url: str, migrada: bool = False) -> None:
    """Espera a que la base acepte conexiones y, si se pide, a que otro proceso termine de migrarla."""
    limite = time.monotonic() + ESPERA_BASE_S
    while True:
        try:
            with conectar(url) as con:
                if not migrada:
                    return
                hechas = {f["nombre"] for f in con.execute("SELECT nombre FROM migraciones")}
            if not (faltan := [a.name for a in _migraciones() if a.name not in hechas]):
                return
            motivo = f"faltan {', '.join(faltan)}"
            if time.monotonic() > limite:
                raise SystemExit(f"La base no se migró: {motivo}")
        except (psycopg.OperationalError, psycopg.errors.UndefinedTable) as e:
            if time.monotonic() > limite:
                raise
            motivo = type(e).__name__
        print(f"Esperando la base de datos: {motivo}", file=sys.stderr)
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
        for archivo in _migraciones():
            if archivo.name not in hechas:
                con.execute(archivo.read_text(encoding="utf-8"))
                con.execute("INSERT INTO migraciones (nombre) VALUES (%s)", [archivo.name])
                aplicadas.append(archivo.name)
    return aplicadas


def dar_clave(url: str, rol: str, clave: str) -> None:
    """El worker y el MCP entran con su propio rol: aunque los engañen, no ven cuentas ni pueden aprobar."""
    if len(clave) < 24:
        raise SystemExit(f"La clave de {rol} necesita al menos 24 caracteres")
    with conectar(url) as con:
        con.execute(sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(rol), sql.Literal(clave)))


def auditar(con: psycopg.Connection, usuario_id, accion: str, objeto=None, **detalle) -> None:
    con.execute("INSERT INTO auditoria (usuario_id, accion, objeto, detalle) VALUES (%s, %s, %s, %s)",
                [usuario_id, accion, str(objeto) if objeto else None, Jsonb(detalle)])
