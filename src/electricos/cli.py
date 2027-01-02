"""CLI: ejecuta cada etapa sin agente y sin base de datos, y administra el servidor."""
import argparse
import getpass
import io
import json
import os
import resource
import signal
import sys
from pathlib import Path


def _diagnosticar(a: argparse.Namespace) -> int:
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


def _reconocer(a: argparse.Namespace) -> int:
    from electricos.extract.extraccion import reconocer_archivo
    e = reconocer_archivo(a.archivo, a.archivo_id, a.metros_por_unidad, a.todas)
    if a.json:
        print(e.model_dump_json(indent=2))
        return 0
    for n in e.niveles:
        escala = n.metros_por_unidad
        print(f"{n.nombre}: {escala.valor or '?'} m por unidad ({escala.origen})")
        for r in e.recintos:
            if r.nivel_id == n.id:
                print(f"  {r.tipo.valor or 'REVISAR'}: {len(r.poligono)} vértices, {r.procedencia.metodo}")
        print(f"  {sum(x.nivel_id == n.id for x in e.aberturas)} aberturas, {sum(x.nivel_id == n.id for x in e.muebles)} muebles")
    for x in e.avisos:
        print(f"  [aviso] {x.codigo} {x.tipo or ''}")
    return 0


def _leer_electrico(a: argparse.Namespace) -> int:
    from collections import Counter

    from electricos.extract.electrico import leer_archivo
    e = leer_archivo(a.archivo, a.archivo_id)
    if a.json:
        print(e.model_dump_json())
        return 0
    veces = Counter(s.forma for s in e.simbolos)
    print(f"{len(e.planta.recintos)} recintos, {len(e.simbolos)} símbolos")
    for i, f in enumerate(e.formas):
        print(f"  {veces[i]:4} {f.clave}: {f.tipo or 'SIN RECONOCER'}{f' (por {f.segun})' if f.segun else ''}")
    return 0


def _control(a: argparse.Namespace) -> int:
    from electricos.extract.control import escribir_control
    from electricos.modelo import Proyecto
    escribir_control(a.original, Proyecto.desde_json(a.proyecto.read_bytes()), a.archivo_id, a.salida)
    return 0


def _retratar(a: argparse.Namespace) -> int:
    from electricos.extract.retrato import retratar_archivo
    from electricos.modelo import Proyecto
    retratar_archivo(a.original, Proyecto.desde_json(a.proyecto.read_bytes()), a.nivel_id, a.salida, a.instalacion)
    return 0


def _electrico(a: argparse.Namespace) -> int:
    from electricos.diseno.plano import escribir_electrico
    from electricos.modelo import Proyecto
    from electricos.ubicacion import Ubicacion
    u = Ubicacion.desde_json(a.ubicacion.read_bytes()) if a.ubicacion else None
    escribir_electrico(a.original, Proyecto.desde_json(a.proyecto.read_bytes()), a.archivo_id, a.salida, u)
    return 0


def _memoria(a) -> int:
    from electricos.memoria import Desfasada, escribir
    from electricos.modelo import Proyecto
    from electricos.ubicacion import Ubicacion
    u = Ubicacion.desde_json(a.ubicacion.read_bytes()) if a.ubicacion else None
    try:
        escribir(Proyecto.desde_json(a.proyecto.read_bytes()), contenido := io.BytesIO(), a.nombre, u)
    except Desfasada:
        print("El proyecto se calculó con otras reglas. Calcúlelo de nuevo antes de escribir la memoria.", file=sys.stderr)
        return 1
    a.salida.write_bytes(contenido.getvalue())
    print(f"Memoria de cálculo en {a.salida}")
    return 0


def _proponer(a: argparse.Namespace) -> int:
    from electricos.diseno.propuesta import proponer
    from electricos.diseno.revisar import revisar
    from electricos.modelo import Proyecto
    p = Proyecto.desde_json(a.proyecto.read_bytes())
    nuevo = Proyecto(**proponer({k: getattr(p, k) for k in Proyecto.model_fields}))
    a.salida.write_text(nuevo.model_dump_json(indent=2), encoding="utf-8")
    print(f"{len(nuevo.dispositivos)} dispositivos y {len(nuevo.circuitos)} circuitos propuestos")
    for h in revisar(nuevo):
        print(f"  [{'falta' if h['bloquea'] else 'aviso'}] {h['texto']}")
    return 0


def _calcular(a: argparse.Namespace) -> int:
    from electricos.flujo.calculo import de_proyecto
    from electricos.modelo import Proyecto
    r = de_proyecto(Proyecto.desde_json(a.proyecto.read_bytes()))
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0
    print(f"BORRADOR - REQUIERE REVISIÓN PROFESIONAL\nNorma {r['norma']}, {r['area_m2']} m2. Supuestos: {r['supuestos'] or 'ninguno'}")
    for x in (*r["tableros"], *r["circuitos"]):
        print(f"{x['id']} {x.get('descripcion', 'Tablero')}")
        for k, v in x["resultados"].items():
            if v:
                print(f"  {k}: {'-' if v['valor'] is None else v['valor']} [{v['estado']}] {v['motivo'] or ''}")
    for v in r["validaciones"]:
        print(f"[{v['resultado']}] {v['objeto_id']} {v['regla_id']}: {v['motivo']}")
    return 0


def _esquema(a: argparse.Namespace) -> int:
    from electricos.modelo import esquemas
    for nombre, esquema in esquemas().items():
        (a.carpeta / nombre).write_text(json.dumps(esquema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


def _migrar(_: argparse.Namespace) -> int:
    from electricos.config import _exigir
    from electricos.flujo.base import dar_clave, esperar_base, migrar
    url = _exigir("DATABASE_URL")
    esperar_base(url)
    print("Migraciones aplicadas:", ", ".join(migrar(url)) or "ninguna")
    for rol, variable in (("electricos_worker", "ELECTRICOS_CLAVE_WORKER"), ("electricos_mcp", "ELECTRICOS_CLAVE_BASE_MCP")):
        if clave := os.environ.get(variable):
            dar_clave(url, rol, clave)
    if token := os.environ.get("ELECTRICOS_RECUPERAR_PROPIETARIO"):
        from electricos.flujo.base import conectar
        from electricos.flujo.recuperar import enlace_propietario
        with conectar(url) as con:
            print("Enlace de recuperación:", "creado" if enlace_propietario(con, token) else "ya existía")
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


def _mcp(_: argparse.Namespace) -> int:
    from electricos.mcp_servidor import servir
    servir()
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
    c = sub.add_parser("reconocer", help="recintos, aberturas y muebles de un DXF")
    c.add_argument("archivo", type=Path)
    c.add_argument("--json", action="store_true")
    c.add_argument("--archivo-id", default="arquitectonico")
    c.add_argument("--metros-por-unidad", type=float, help="escala conocida; sin ella se estima por las puertas")
    c.add_argument("--todas", action="store_true", help="no quita las copias de una misma casa")
    c.add_argument("--limite-mb", type=int)
    c.set_defaults(f=_reconocer)
    c = sub.add_parser("leer-electrico", help="símbolos y cuartos de un plano eléctrico ya hecho")
    c.add_argument("archivo", type=Path)
    c.add_argument("--json", action="store_true")
    c.add_argument("--archivo-id", default="electrico")
    c.add_argument("--limite-mb", type=int)
    c.set_defaults(f=_leer_electrico)
    for orden, ayuda in (("control", "copia del plano con los recintos dibujados en capas nuevas"),
                         ("electrico", "copia del plano con la instalación, los cuadros y el unifilar en capas nuevas")):
        c = sub.add_parser(orden, help=ayuda)
        c.add_argument("original", type=Path)
        c.add_argument("proyecto", type=Path, help="JSON de la revisión")
        c.add_argument("archivo_id")
        c.add_argument("salida", type=Path)
        c.add_argument("--ubicacion", type=Path, help="JSON con los datos del cajetín y la ubicación")
        c.add_argument("--limite-mb", type=int)
        c.set_defaults(f={"control": _control, "electrico": _electrico}[orden])
    c = sub.add_parser("retratar", help="imagen de una planta con los cuartos numerados o la instalación, sin textos del plano")
    c.add_argument("original", type=Path)
    c.add_argument("proyecto", type=Path, help="JSON de la revisión")
    c.add_argument("nivel_id")
    c.add_argument("salida", type=Path)
    c.add_argument("--instalacion", action="store_true", help="con los dispositivos y una cuadrícula de un metro")
    c.add_argument("--limite-mb", type=int)
    c.set_defaults(f=_retratar)
    c = sub.add_parser("proponer", help="ubica tomacorrientes, luces, equipos y tablero en una revisión")
    c.add_argument("proyecto", type=Path, help="JSON de la revisión")
    c.add_argument("salida", type=Path, help="JSON con la propuesta")
    c.set_defaults(f=_proponer)
    c = sub.add_parser("calcular", help="cuadro de cargas y validaciones de una revisión")
    c.add_argument("proyecto", type=Path, help="JSON de la revisión")
    c.add_argument("--json", action="store_true")
    c.set_defaults(f=_calcular)
    c = sub.add_parser("memoria", help="memoria de cálculo en Word de una revisión ya diseñada")
    c.add_argument("proyecto", type=Path)
    c.add_argument("salida", type=Path)
    c.add_argument("--nombre", default="Vivienda", help="nombre del proyecto en la portada")
    c.add_argument("--ubicacion", type=Path, help="JSON con la ubicación")
    c.set_defaults(f=_memoria)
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
    sub.add_parser("mcp", help="las herramientas del asistente").set_defaults(f=_mcp)
    a = p.parse_args(argv)
    if getattr(a, "limite_mb", None):
        resource.setrlimit(resource.RLIMIT_AS, (a.limite_mb * 1024 * 1024,) * 2)
    return a.f(a)


if __name__ == "__main__":
    sys.exit(main())
