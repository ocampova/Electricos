"""Cola en Postgres y ejecución de cada archivo en un proceso aislado."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from electricos.config import Config
from electricos.flujo.base import conectar
from electricos.ingest.diagnostico import Diagnostico
from electricos.ingest.lectura import sha256

MAX_INTENTOS = 3
ESPERA_REINTENTO_S = 30  # se multiplica por el número de intento
LIMITE_S = 300
LIMITE_MB = 4096
# Un trabajo tomado hace más de esto quedó huérfano: su worker murió.
HUERFANO_S = LIMITE_S * 3


class ErrorDeTrabajo(Exception):
    """El mensaje se muestra al usuario: no lleva rutas ni detalles internos."""


def encolar(con: psycopg.Connection, archivo_id) -> bool:
    """False si el archivo es reservado o ya tiene un trabajo activo."""
    return con.execute(
        "INSERT INTO trabajos (tipo, archivo_id) SELECT 'diagnosticar', a.id FROM archivos a "
        "JOIN proyectos p ON p.id = a.proyecto_id WHERE a.id = %s AND p.uso <> 'reservado' "
        "ON CONFLICT DO NOTHING", [archivo_id]).rowcount == 1


def tomar(con: psycopg.Connection) -> dict | None:
    con.execute("UPDATE trabajos SET estado = 'fallido', error = 'El proceso se interrumpió varias veces', "
                "terminado = now() WHERE estado = 'en_curso' AND intentos >= %s "
                "AND tomado < now() - make_interval(secs => %s)", [MAX_INTENTOS, HUERFANO_S])
    return con.execute(
        "UPDATE trabajos t SET estado = 'en_curso', tomado = now(), intentos = intentos + 1 FROM archivos a "
        "WHERE a.id = t.archivo_id AND t.id = (SELECT id FROM trabajos WHERE (estado = 'pendiente' "
        "AND (tomado IS NULL OR tomado < now() - make_interval(secs => intentos * %s))) "
        "OR (estado = 'en_curso' AND tomado < now() - make_interval(secs => %s)) "
        "ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1) "
        "RETURNING t.id, t.intentos, a.id AS archivo_id, a.sha256, a.formato",
        [ESPERA_REINTENTO_S, HUERFANO_S]).fetchone()


def _diagnosticar_aislado(ruta: Path, dibujo: Path) -> Diagnostico:
    """Un archivo dañado o malicioso no puede tumbar al worker ni leer sus credenciales."""
    entorno = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "PYTHONPATH", "TMPDIR")}
    entorno["HOME"] = str(ruta.parent)
    try:
        p = subprocess.run([sys.executable, "-m", "electricos.cli", "diagnosticar", str(ruta), "--json", "--dibujo", str(dibujo),
                            "--limite-mb", str(LIMITE_MB)],
                           env=entorno, cwd=ruta.parent, capture_output=True, timeout=LIMITE_S, check=False)
    except subprocess.TimeoutExpired as e:
        raise ErrorDeTrabajo(f"El análisis pasó de {LIMITE_S // 60} minutos") from e
    if p.returncode != 0:
        print(p.stderr.decode(errors="replace")[-2000:], file=sys.stderr)
        raise ErrorDeTrabajo("El análisis falló o necesitó demasiada memoria")
    return Diagnostico.desde_json(p.stdout)


def procesar_uno(cfg: Config) -> bool:
    """Procesa un trabajo. False si la cola está vacía."""
    with conectar(cfg.base_datos) as con:
        t = tomar(con)
    if t is None:
        return False
    error = diagnostico = dibujo_sha = miniatura = None
    try:
        with tempfile.TemporaryDirectory(prefix="electricos_") as carpeta:
            ruta = Path(carpeta) / f"original.{t['formato']}"
            cfg.almacen.descargar(t["sha256"], ruta)
            if sha256(ruta) != t["sha256"]:
                raise ErrorDeTrabajo("El archivo guardado no coincide con el original")
            diagnostico = _diagnosticar_aislado(ruta, vista := Path(carpeta) / "vista.gz")
            if vista.exists():
                miniatura = vista.with_suffix(".mini").read_text() or None
                cfg.almacen.guardar(dibujo_sha := sha256(vista), vista)
    except (SystemExit, KeyboardInterrupt):  # apagado: el trabajo vuelve a la cola sin gastar un intento
        with conectar(cfg.base_datos) as con:
            con.execute("UPDATE trabajos SET estado = 'pendiente', intentos = intentos - 1, tomado = NULL "
                        "WHERE id = %s AND estado = 'en_curso' AND intentos = %s", [t["id"], t["intentos"]])
        raise
    except ErrorDeTrabajo as e:
        error, reintentar = str(e), False  # el mismo archivo daría el mismo resultado
    except Exception as e:  # red o almacenamiento: vale la pena reintentar
        print(f"trabajo {t['id']}: {type(e).__name__}: {e}", file=sys.stderr)
        diagnostico = None
        error, reintentar = "No se pudo leer el archivo guardado", t["intentos"] < MAX_INTENTOS
    with conectar(cfg.base_datos) as con:
        # Si otro worker lo retomó, `intentos` cambió y este resultado se descarta.
        vigente = con.execute(
            "UPDATE trabajos SET estado = %s, error = %s, terminado = now() "
            "WHERE id = %s AND estado = 'en_curso' AND intentos = %s",
            ["listo" if diagnostico else "pendiente" if reintentar else "fallido", error, t["id"], t["intentos"]],
        ).rowcount
        if vigente and diagnostico:
            con.execute("INSERT INTO diagnosticos (archivo_id, resultado, dibujo_sha256, miniatura) "
                        "VALUES (%s, %s, %s, %s)",
                        [t["archivo_id"], Jsonb(diagnostico.model_dump(mode="json")), dibujo_sha, miniatura])
    return True


def worker(cfg: Config, pausa_s: float = 2) -> None:
    while True:
        try:
            if procesar_uno(cfg):
                continue
        except Exception as e:  # un error no detiene la cola; el trabajo se retoma como huérfano
            print(f"worker: {type(e).__name__}: {e}", file=sys.stderr)
        time.sleep(pausa_s)
