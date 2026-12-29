import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import conninfo

from electricos.flujo import base

RAIZ = Path(__file__).parents[1]
PLANTAS = sorted((RAIZ / "tests/plantas").glob("*.json"))


def generar_planta(origen, carpeta):
    """(JSON de origen, DXF sintético): el JSON sirve como verdad conocida para probar un lector de DXF."""
    salida = carpeta / f"{origen.stem}.dxf"
    subprocess.run([sys.executable, RAIZ / "terceros/autocad-claude-skills/planta_arquitectonica.py",
                    origen, salida], check=True, capture_output=True, text=True)
    return origen, salida


@pytest.fixture(scope="session", params=PLANTAS, ids=lambda p: p.stem)
def planta_dxf(request, tmp_path_factory):
    return generar_planta(request.param, tmp_path_factory.mktemp("plantas"))


@pytest.fixture(scope="session")
def servidor_pg(tmp_path_factory):
    """URL de un Postgres para pruebas: el de ELECTRICOS_TEST_PG o uno temporal."""
    if url := os.environ.get("ELECTRICOS_TEST_PG"):
        yield url
        return
    binarios = sorted(Path("/usr/lib/postgresql").glob("*/bin"))
    if not binarios:
        pytest.skip("no hay Postgres: instalarlo o definir ELECTRICOS_TEST_PG")
    carpeta = Path(tempfile.mkdtemp(prefix="electricos_pg_"))
    como = []
    if os.geteuid() == 0:  # Postgres no arranca como root
        como = ["runuser", "-u", "postgres", "--"]
        shutil.chown(carpeta, "postgres")
    datos = carpeta / "datos"

    def pg(programa, *args):
        subprocess.run([*como, binarios[-1] / programa, *args], check=True, capture_output=True, cwd=carpeta)

    pg("initdb", "-D", datos, "-U", "postgres", "-A", "trust", "-E", "UTF8")
    pg("pg_ctl", "-D", datos, "-w", "-l", carpeta / "log", "-o", f"-c listen_addresses= -k {carpeta} -c fsync=off", "start")
    yield f"postgresql://postgres@/postgres?host={carpeta}"
    pg("pg_ctl", "-D", datos, "-m", "immediate", "stop")
    shutil.rmtree(carpeta)


@pytest.fixture
def base_datos(servidor_pg):
    """Una base nueva y migrada por prueba."""
    nombre = f"prueba_{uuid.uuid4().hex}"
    with psycopg.connect(servidor_pg, autocommit=True) as con:
        con.execute(f"CREATE DATABASE {nombre}")
    url = conninfo.make_conninfo(servidor_pg, dbname=nombre)
    base.migrar(url)
    yield url
    with psycopg.connect(servidor_pg, autocommit=True) as con:
        con.execute(f"DROP DATABASE {nombre} WITH (FORCE)")
