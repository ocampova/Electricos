"""Cola en Postgres y ejecución de cada archivo en un proceso aislado."""
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from electricos.config import Config
from electricos.extract.electrico import VERSION, LecturaElectrica
from electricos.extract.extraccion import Extraccion
from electricos.flujo import pedidos, revisiones, segunda, ubicaciones
from electricos.flujo.base import conectar, esperar_base
from electricos.ingest.convertidor import instalado
from electricos.ingest.diagnostico import Diagnostico
from electricos.ingest.lectura import sha256

MAX_INTENTOS = 3
ESPERA_REINTENTO_S = 30  # se multiplica por el número de intento
LIMITE_S = 300
LIMITE_MB = 4096
SIN_MEMORIA = b"MemoryError", b"bad_alloc", b"Cannot allocate memory", b"failed to map segment"
# Un trabajo tomado hace más de esto quedó huérfano: su worker murió.
HUERFANO_S = LIMITE_S * 3


class ErrorDeTrabajo(Exception):
    """El mensaje se muestra al usuario: no lleva rutas ni detalles internos."""


def encolar(con: psycopg.Connection, archivo_id) -> bool:
    """False si el archivo es reservado, ya se cambió por otro o ya tiene un trabajo activo."""
    return con.execute(
        "INSERT INTO trabajos (tipo, archivo_id) SELECT 'diagnosticar', a.id FROM archivos a "
        "JOIN proyectos p ON p.id = a.proyecto_id WHERE a.id = %s AND p.uso <> 'reservado' AND a.reemplazado IS NULL "
        "ON CONFLICT DO NOTHING", [archivo_id]).rowcount == 1


def encolar_reconocimiento(con: psycopg.Connection, archivo_id, metros_por_unidad: float | None = None, todas: bool = False) -> bool:
    """False si el archivo no es un arquitectónico legible, es reservado o ya se está reconociendo."""
    return con.execute(
        "INSERT INTO trabajos (tipo, archivo_id, metros_por_unidad, todas) SELECT 'reconocer', a.id, %s, %s FROM archivos a "
        "JOIN proyectos p ON p.id = a.proyecto_id WHERE a.id = %s AND p.uso <> 'reservado' AND a.reemplazado IS NULL AND a.rol = 'arquitectonico' "
        "AND (SELECT resultado->>'estado' FROM diagnosticos WHERE archivo_id = a.id ORDER BY id DESC LIMIT 1) = 'leido' "
        "ON CONFLICT DO NOTHING", [metros_por_unidad, todas, archivo_id]).rowcount == 1


def encolar_lectura(con: psycopg.Connection, archivo_id) -> bool:
    """Leer la instalación de un plano ya hecho. False si no es de esos, es reservado o ya se está leyendo."""
    return con.execute(
        "INSERT INTO trabajos (tipo, archivo_id) SELECT 'leer', a.id FROM archivos a "
        "JOIN proyectos p ON p.id = a.proyecto_id WHERE a.id = %s AND p.uso <> 'reservado' AND a.reemplazado IS NULL AND a.rol IN ('electrico_historico', 'entregado') "
        "AND (SELECT resultado->>'estado' FROM diagnosticos WHERE archivo_id = a.id ORDER BY id DESC LIMIT 1) = 'leido' "
        "ON CONFLICT DO NOTHING", [archivo_id]).rowcount == 1


def completar(con: psycopg.Connection) -> None:
    """Pone al día los archivos analizados con una versión anterior del programa."""
    con.execute(
        "INSERT INTO trabajos (tipo, archivo_id) SELECT 'diagnosticar', a.id FROM archivos a "
        "JOIN proyectos p ON p.id = a.proyecto_id CROSS JOIN LATERAL "
        "(SELECT resultado FROM diagnosticos WHERE archivo_id = a.id ORDER BY id DESC LIMIT 1) d "
        "WHERE p.uso <> 'reservado' AND a.reemplazado IS NULL AND p.eliminado IS NULL AND a.rol = 'arquitectonico' AND d.resultado->>'estado' = 'leido' "
        "AND NOT d.resultado ? 'origen' ON CONFLICT DO NOTHING")
    con.execute(
        "INSERT INTO trabajos (tipo, archivo_id) SELECT 'leer', a.id FROM archivos a "
        "JOIN proyectos p ON p.id = a.proyecto_id CROSS JOIN LATERAL "
        "(SELECT resultado FROM diagnosticos WHERE archivo_id = a.id ORDER BY id DESC LIMIT 1) d "
        "WHERE p.uso <> 'reservado' AND a.reemplazado IS NULL AND p.eliminado IS NULL AND a.rol = 'electrico_historico' AND d.resultado->>'estado' = 'leido' "
        "AND NOT EXISTS (SELECT FROM trabajos WHERE archivo_id = a.id AND tipo = 'leer') ON CONFLICT DO NOTHING")
    # Lo que se leyó con un lector anterior. Si la relectura falla no se repite sola en cada arranque.
    con.execute(
        "INSERT INTO trabajos (tipo, archivo_id) SELECT 'leer', a.id FROM archivos a "
        "JOIN proyectos p ON p.id = a.proyecto_id CROSS JOIN LATERAL "
        "(SELECT resultado, creada FROM lecturas WHERE archivo_id = a.id ORDER BY id DESC LIMIT 1) l "
        "WHERE p.uso <> 'reservado' AND a.reemplazado IS NULL AND p.eliminado IS NULL AND coalesce((l.resultado::jsonb->>'version')::int, 1) < %s "
        "AND NOT EXISTS (SELECT FROM trabajos WHERE archivo_id = a.id AND tipo = 'leer' AND creado > l.creada) ON CONFLICT DO NOTHING", [VERSION])
    if instalado().disponible():  # los DWG que se subieron cuando todavía no se podían abrir
        con.execute(
            "INSERT INTO trabajos (tipo, archivo_id) SELECT 'diagnosticar', a.id FROM archivos a "
            "JOIN proyectos p ON p.id = a.proyecto_id CROSS JOIN LATERAL "
            "(SELECT resultado FROM diagnosticos WHERE archivo_id = a.id ORDER BY id DESC LIMIT 1) d "
            "WHERE p.uso <> 'reservado' AND a.reemplazado IS NULL AND p.eliminado IS NULL AND d.resultado->'hallazgos'->0->>'codigo' = 'dwg_sin_convertidor' ON CONFLICT DO NOTHING")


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
        "RETURNING t.id, t.tipo, t.intentos, t.revision_id, t.metros_por_unidad, t.todas, a.id AS archivo_id, a.proyecto_id, "
        "a.sha256, a.formato",
        [ESPERA_REINTENTO_S, HUERFANO_S]).fetchone()


def _aislado(carpeta: Path, orden: str, *args) -> bytes:
    """Un archivo dañado o malicioso no puede tumbar al worker ni leer sus credenciales."""
    entorno = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL", "PYTHONPATH", "TMPDIR", "ELECTRICOS_MAPEO", "ELECTRICOS_CONVERTIDOR")}
    entorno["HOME"] = str(carpeta)
    try:
        p = subprocess.run([sys.executable, "-m", "electricos.cli", orden, *map(str, args), "--limite-mb", str(LIMITE_MB)],
                           env=entorno, cwd=carpeta, capture_output=True, timeout=LIMITE_S, check=False)
    except subprocess.TimeoutExpired as e:
        raise ErrorDeTrabajo(f"El análisis pasó de {LIMITE_S // 60} minutos") from e
    if p.returncode != 0:
        print(p.stderr.decode(errors="replace")[-2000:], file=sys.stderr)
        if p.returncode < 0 or any(x in p.stderr for x in SIN_MEMORIA):
            raise ErrorDeTrabajo("El plano necesitó demasiada memoria")
        raise ErrorDeTrabajo("El programa tuvo un error al analizar el plano. Hay que corregir el programa, no el archivo")
    return p.stdout


# Cada etapa hace lo pesado sin conexión y devuelve la función que guarda el resultado, en la misma transacción que
# cierra el trabajo.
Guardar = Callable[[psycopg.Connection], object]


def _diagnosticar(cfg: Config, t: dict, original: Path, carpeta: Path) -> Guardar:
    vista, miniatura, dibujo_sha = carpeta / "vista.gz", None, None
    d = Diagnostico.desde_json(_aislado(carpeta, "diagnosticar", original, "--json", "--dibujo", vista))
    if vista.exists():
        miniatura = vista.with_suffix(".mini").read_text() or None
        cfg.almacen.guardar(dibujo_sha := sha256(vista), vista)

    def guardar(con: psycopg.Connection) -> None:
        con.execute("INSERT INTO diagnosticos (archivo_id, resultado, dibujo_sha256, miniatura) VALUES (%s, %s, %s, %s)",
                    [t["archivo_id"], Jsonb(d.model_dump(mode="json")), dibujo_sha, miniatura])
        # Repetir el análisis no borra lo que una persona ya corrigió.
        if not con.execute("SELECT 1 FROM revisiones WHERE archivo_id = %s LIMIT 1", [t["archivo_id"]]).fetchone():
            encolar_reconocimiento(con, t["archivo_id"])
        encolar_lectura(con, t["archivo_id"])
    return guardar


def _leer(_: Config, t: dict, original: Path, carpeta: Path) -> Guardar:
    texto = _aislado(carpeta, "leer-electrico", original, "--json", "--archivo-id", t["archivo_id"]).decode()
    LecturaElectrica.desde_json(texto)
    return lambda con: con.execute("INSERT INTO lecturas (archivo_id, resultado) VALUES (%s, %s)", [t["archivo_id"], texto])


def _reconocer(cfg: Config, t: dict, original: Path, carpeta: Path) -> Guardar:
    escala = ["--metros-por-unidad", t["metros_por_unidad"]] if t["metros_por_unidad"] else []
    escala += ["--todas"] if t["todas"] else []
    e = Extraccion.desde_json(_aislado(carpeta, "reconocer", original, "--json", "--archivo-id", t["archivo_id"], *escala))
    archivo = {"id": t["archivo_id"], "formato": t["formato"], "sha256": t["sha256"]}

    def guardar(con: psycopg.Connection) -> None:
        r = revisiones.agregar_extraccion(con, t["proyecto_id"], archivo, e)
        if r and cfg.hermes_url:
            segunda.al_leer(con, t["proyecto_id"], str(t["archivo_id"]), r, [a.model_dump(mode="json") for a in e.avisos])
    return guardar


def _plano(cfg: Config, t: dict, original: Path, carpeta: Path) -> Guardar:
    """El plano de control o el eléctrico: la orden de consola se llama como el tipo de trabajo."""
    contrato, salida, lugar, extra = carpeta / "proyecto.json", carpeta / "salida.dxf", carpeta / "ubicacion.json", []
    with conectar(cfg.base_datos) as con:
        fila = con.execute("SELECT contenido FROM revisiones WHERE id = %s", [t["revision_id"]]).fetchone()
        usada, u = ubicaciones.ultima(con, t["proyecto_id"]) if t["tipo"] == "electrico" else (None, None)
    contrato.write_text(fila["contenido"], encoding="utf-8")
    if u:
        lugar.write_text(u.model_dump_json(), encoding="utf-8")
        extra = ["--ubicacion", lugar]
    _aislado(carpeta, t["tipo"], original, contrato, t["archivo_id"], salida, *extra)
    cfg.almacen.guardar(sha := sha256(salida), salida)

    def guardar(con: psycopg.Connection) -> None:
        con.execute("INSERT INTO salidas (revision_id, archivo_id, tipo, sha256) VALUES (%s, %s, %s, %s)",
                    [t["revision_id"], t["archivo_id"], t["tipo"], sha])
        if t["tipo"] == "electrico":  # si la cambiaron mientras se dibujaba, su trabajo chocó con este y no entró en la cola
            revisiones.bloquear(con, t["proyecto_id"])
            if ubicaciones.ultima(con, t["proyecto_id"])[0] != usada:
                ubicaciones.repetir_plano(con, t["archivo_id"], t["revision_id"])
    return guardar


ETAPAS = {"diagnosticar": _diagnosticar, "reconocer": _reconocer, "control": _plano, "electrico": _plano, "leer": _leer}


def procesar_uno(cfg: Config) -> bool:
    """Procesa un trabajo. False si la cola está vacía."""
    with conectar(cfg.base_datos) as con:
        t = tomar(con)
    if t is None:
        return False
    error = guardar = None
    try:
        with tempfile.TemporaryDirectory(prefix="electricos_") as carpeta:
            ruta = Path(carpeta) / f"original.{t['formato']}"
            cfg.almacen.descargar(t["sha256"], ruta)
            if sha256(ruta) != t["sha256"]:
                raise ErrorDeTrabajo("El archivo guardado no coincide con el original")
            guardar = ETAPAS[t["tipo"]](cfg, t, ruta, Path(carpeta))
    except (SystemExit, KeyboardInterrupt):  # apagado: el trabajo vuelve a la cola sin gastar un intento
        with conectar(cfg.base_datos) as con:
            con.execute("UPDATE trabajos SET estado = 'pendiente', intentos = intentos - 1, tomado = NULL "
                        "WHERE id = %s AND estado = 'en_curso' AND intentos = %s", [t["id"], t["intentos"]])
        raise
    except ErrorDeTrabajo as e:
        error, reintentar = str(e), False  # el mismo archivo daría el mismo resultado
    except Exception as e:  # red o almacenamiento: vale la pena reintentar
        print(f"trabajo {t['id']}: {type(e).__name__}: {e}", file=sys.stderr)
        guardar = None
        error, reintentar = "No se pudo leer el archivo guardado", t["intentos"] < MAX_INTENTOS
    with conectar(cfg.base_datos) as con:
        # Si otro worker lo retomó, `intentos` cambió y este resultado se descarta.
        vigente = con.execute(
            "UPDATE trabajos SET estado = %s, error = %s, terminado = now() "
            "WHERE id = %s AND estado = 'en_curso' AND intentos = %s",
            ["listo" if guardar else "pendiente" if reintentar else "fallido", error, t["id"], t["intentos"]],
        ).rowcount
        if vigente and guardar:
            guardar(con)
    return True


def worker(cfg: Config, pausa_s: float = 2) -> None:
    esperar_base(cfg.base_datos, migrada=True)  # arranca a la vez que la web, que es quien migra
    with conectar(cfg.base_datos) as con:
        completar(con)
    pedidos.atender(cfg)
    segunda.atender(cfg)
    while True:
        try:
            if procesar_uno(cfg):
                continue
        except Exception as e:  # un error no detiene la cola; el trabajo se retoma como huérfano
            print(f"worker: {type(e).__name__}: {e}", file=sys.stderr)
        time.sleep(pausa_s)
