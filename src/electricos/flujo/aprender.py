"""Aprender de las correcciones de un equipo de trabajo. El programa sugiere; una persona adopta, descarta o vuelve atrás."""
import psycopg
from psycopg.types.json import Jsonb

from electricos.diseno.catalogo import catalogo
from electricos.diseno.criterios import Casa, Criterios, Sugerencia, describir, sugerir
from electricos.flujo import revisiones
from electricos.flujo.base import auditar
from electricos.modelo import Proyecto

MAX_CASAS = 12  # las más recientes: las costumbres cambian y la comparación tiene que ser inmediata
_guardadas: dict[tuple, tuple[int, list[Sugerencia]]] = {}


def _ultimo(con: psycopg.Connection, equipo_id) -> dict:
    fila = con.execute("SELECT numero, contenido FROM criterios WHERE equipo_id = %s ORDER BY numero DESC LIMIT 1", [equipo_id]).fetchone()
    return {"numero": fila["numero"], "criterios": Criterios(**fila["contenido"])} if fila else {"numero": 0, "criterios": Criterios()}


def de_proyecto(con: psycopg.Connection, proyecto_id) -> dict:
    return _ultimo(con, con.execute("SELECT equipo_id FROM proyectos WHERE id = %s", [proyecto_id]).fetchone()["equipo_id"])


def _filas(con: psycopg.Connection, equipo_id) -> list[dict]:
    """La última aprobación de cada casa. Los históricos y los reservados no participan."""
    return con.execute(
        "SELECT * FROM (SELECT DISTINCT ON (a.proyecto_id) a.id, a.proyecto_id, a.revision_id, a.acierto FROM aprobaciones a "
        "JOIN proyectos p ON p.id = a.proyecto_id WHERE p.equipo_id = %s AND p.uso = 'operacion' AND a.etapa = 'diseno' "
        "ORDER BY a.proyecto_id, a.id DESC) x WHERE NOT coalesce((acierto->>'especial')::boolean, false) ORDER BY id DESC LIMIT %s",
        [equipo_id, MAX_CASAS]).fetchall()


def _casa(con: psycopg.Connection, f: dict) -> Casa:
    leer = lambda sql, v: Proyecto.desde_json(con.execute(f"SELECT contenido FROM revisiones WHERE {sql}", v).fetchone()["contenido"])  # noqa: E731
    return Casa(str(f["proyecto_id"]), leer("proyecto_id = %s AND numero = %s", [f["proyecto_id"], f["acierto"]["revision_propuesta"]]),
                leer("id = %s", [f["revision_id"]]))


def _sugerencias(con: psycopg.Connection, equipo_id) -> tuple[dict, list[dict], list[Sugerencia]]:
    actual, filas = _ultimo(con, equipo_id), _filas(con, equipo_id)
    descartadas = {f["clave"]: f["veces"] for f in con.execute(
        "SELECT clave, max(veces) AS veces FROM sugerencias_descartadas WHERE equipo_id = %s GROUP BY clave", [equipo_id])}
    # Medir tarda un segundo o dos: solo se repite si cambió algo.
    marca = actual["numero"], tuple(f["id"] for f in filas), tuple(sorted(descartadas.items()))
    if _guardadas.get(equipo_id, (None,))[0] != marca:
        _guardadas[equipo_id] = marca, sugerir([_casa(con, f) for f in filas], actual["criterios"], descartadas)
    return actual, filas, _guardadas[equipo_id][1]


def ver(con: psycopg.Connection, equipo_id) -> dict:
    actual, filas, sugerencias = _sugerencias(con, equipo_id)
    versiones = con.execute("SELECT c.numero, c.motivo, c.creado, u.nombre FROM criterios c JOIN usuarios u ON u.id = c.creado_por "
                            "WHERE c.equipo_id = %s ORDER BY c.numero DESC", [equipo_id]).fetchall()
    # Qué parte de cada propuesta quedó sin tocar, de la más vieja a la más nueva.
    acierto = [round(100 * f["acierto"]["sin_cambio"] / f["acierto"]["propuestos"]) for f in reversed(filas) if f["acierto"].get("propuestos")]
    return {"numero": actual["numero"], "casas": len(filas), "acierto": acierto, "costumbres": describir(actual["criterios"]),
            "sugerencias": [{"huella": s.huella, "que": s.clave.split(":")[0], **s.dato, "veces": s.veces, "de": s.de, "antes": s.antes, "despues": s.despues}
                            for s in sugerencias],
            "versiones": versiones, "tipos": {k: t.nombre for k, t in catalogo().tipos.items()}}


def _buscar(con: psycopg.Connection, equipo_id, huella: str) -> tuple[dict, Sugerencia]:
    con.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", [str(equipo_id)])
    actual, _, sugerencias = _sugerencias(con, equipo_id)
    if (s := next((s for s in sugerencias if s.huella == huella), None)) is None:
        raise revisiones.Desactualizada
    return actual, s


def _guardar(con: psycopg.Connection, equipo_id, numero: int, c: Criterios, motivo: dict, usuario_id) -> None:
    con.execute("INSERT INTO criterios (equipo_id, numero, contenido, motivo, creado_por) VALUES (%s, %s, %s, %s, %s)",
                [equipo_id, numero, Jsonb(c.model_dump(mode="json")), Jsonb(motivo), usuario_id])
    auditar(con, usuario_id, "criterios_cambiados", equipo_id, numero=numero, **motivo)


def adoptar(con: psycopg.Connection, equipo_id, huella: str, usuario_id) -> None:
    actual, s = _buscar(con, equipo_id, huella)
    _guardar(con, equipo_id, actual["numero"] + 1, s.criterios, {"que": s.clave.split(":")[0], **s.dato}, usuario_id)


def descartar(con: psycopg.Connection, equipo_id, huella: str, usuario_id) -> None:
    _, s = _buscar(con, equipo_id, huella)
    con.execute("INSERT INTO sugerencias_descartadas (equipo_id, clave, veces, descartada_por) VALUES (%s, %s, %s, %s)", [equipo_id, s.clave, s.veces, usuario_id])
    auditar(con, usuario_id, "sugerencia_descartada", equipo_id, clave=s.clave, veces=s.veces)


def volver(con: psycopg.Connection, equipo_id, numero: int, usuario_id) -> None:
    """Deja vigente una versión anterior; la 0 es el programa sin costumbres aprendidas."""
    con.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 1))", [str(equipo_id)])
    actual = _ultimo(con, equipo_id)
    fila = con.execute("SELECT contenido FROM criterios WHERE equipo_id = %s AND numero = %s", [equipo_id, numero]).fetchone()
    if numero >= actual["numero"] or (numero and not fila):
        raise revisiones.CambioInvalido("Esa versión no existe o ya es la actual")
    _guardar(con, equipo_id, actual["numero"] + 1, Criterios(**fila["contenido"]) if fila else Criterios(), {"que": "volver", "valor": numero}, usuario_id)
