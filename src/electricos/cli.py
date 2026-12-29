"""CLI: ejecuta cada etapa sin agente y sin base de datos, y administra el servidor."""
import argparse
import getpass
import json
import resource
import signal
import sys
from pathlib import Path


def _diagnosticar(a: argparse.Namespace) -> int:
    if a.limite_mb:
        resource.setrlimit(resource.RLIMIT_AS, (a.limite_mb * 1024 * 1024,) * 2)
    from electricos.ingest.diagnostico import analizar
    from electricos.ingest.dibujo import miniatura
    d, dibujo = analizar(a.archivo)
    if a.dibujo and dibujo:
        a.dibujo.write_bytes(dibujo.comprimir())
        a.dibujo.with_suffix(".mini").write_text(miniatura(dibujo) or "")
    if a.json:
        print(d.model_dump_json(indent=2))
        return 0
    print(f"{a.archivo.name}: {d.estado}, calidad {d.calidad}")
    if d.unidades:
        print(f"  Unidades: declara {d.unidades.declarada or 'ninguna'}, por puertas {d.unidades.estimada or 'sin datos'}")
        print(f"  {d.entidades} entidades, {len(d.capas)} capas, {len(d.bloques)} bloques, {len(d.xrefs)} xrefs")
    for h in d.hallazgos:
        print(f"  [{h.gravedad}] {h.mensaje} {h.accion}")
    return 0


def _esquema(a: argparse.Namespace) -> int:
    from electricos.modelo import esquemas
    for nombre, esquema in esquemas().items():
        (a.carpeta / nombre).write_text(json.dumps(esquema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


def _migrar(_: argparse.Namespace) -> int:
    from electricos.config import _exigir
    from electricos.flujo.base import esperar_base, migrar
    esperar_base(_exigir("DATABASE_URL"))
    print("Migraciones aplicadas:", ", ".join(migrar(_exigir("DATABASE_URL"))) or "ninguna")
    return 0


def _pedir_clave() -> str:
    clave = getpass.getpass("Clave: ")
    if clave != getpass.getpass("Repetir clave: "):
        sys.exit("Las claves no coinciden")
    return clave


def _crear_usuario(a: argparse.Namespace) -> int:
    from electricos.config import _exigir
    from electricos.flujo import equipos, usuarios
    from electricos.flujo.base import conectar
    clave = _pedir_clave()
    try:
        with conectar(_exigir("DATABASE_URL")) as con:
            equipos.crear(con, a.equipo, usuarios.crear(con, a.usuario, a.nombre, clave))
    except (ValueError, equipos.NoSePuede) as e:
        sys.exit(str(e))
    print("Usuario y equipo creados")
    return 0


def _reponer_clave(a: argparse.Namespace) -> int:
    from electricos.config import _exigir
    from electricos.flujo import usuarios
    from electricos.flujo.base import conectar
    clave = _pedir_clave()
    try:
        with conectar(_exigir("DATABASE_URL")) as con:
            usuarios.reponer_clave(con, a.usuario, clave)
    except ValueError as e:
        sys.exit(str(e))
    print("Clave repuesta")
    return 0


def _worker(_: argparse.Namespace) -> int:
    from electricos.config import desde_entorno
    from electricos.flujo.trabajos import worker
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    worker(desde_entorno())
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="electricos", description=__doc__)
    sub = p.add_subparsers(required=True)
    c = sub.add_parser("diagnosticar", help="reporte de un DWG o DXF")
    c.add_argument("archivo", type=Path)
    c.add_argument("--json", action="store_true")
    c.add_argument("--dibujo", type=Path, help="guarda también la vista previa (JSON comprimido)")
    c.add_argument("--limite-mb", type=int)
    c.set_defaults(f=_diagnosticar)
    c = sub.add_parser("esquema", help="genera los esquemas JSON desde los modelos")
    c.add_argument("carpeta", type=Path, nargs="?", default=Path("esquema"))
    c.set_defaults(f=_esquema)
    sub.add_parser("migrar", help="actualiza la base de datos").set_defaults(f=_migrar)
    c = sub.add_parser("crear-usuario", help="crea una cuenta con su propio equipo; pide la clave")
    c.add_argument("usuario")
    c.add_argument("nombre")
    c.add_argument("equipo")
    c.set_defaults(f=_crear_usuario)
    c = sub.add_parser("reponer-clave", help="cambia una clave olvidada")
    c.add_argument("usuario")
    c.set_defaults(f=_reponer_clave)
    sub.add_parser("worker", help="procesa la cola").set_defaults(f=_worker)
    a = p.parse_args(argv)
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
