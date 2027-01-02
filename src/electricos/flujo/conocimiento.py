"""La base de conocimiento de un equipo: los planos ya hechos que subió y las casas que entregó."""
from collections import Counter, OrderedDict

import psycopg

from electricos import unidades
from electricos.diseno.catalogo import catalogo
from electricos.diseno.criterios import Casa
from electricos.diseno.historico import con_retoques, cuentas, de_plano, por_reconocer, tipos_de
from electricos.extract.electrico import LecturaElectrica
from electricos.flujo import revisiones
from electricos.flujo.base import auditar
from electricos.modelo import Proyecto

MAX_CASAS = 40  # las más recientes: las costumbres cambian
MAX_NOTAS = 8  # planos de los que se le cuentan las costumbres al asistente
_casas: OrderedDict[tuple, tuple[Casa | None, dict]] = OrderedDict()  # leer una casa toma una décima de segundo


class Entregado(Exception):
    """El proyecto está cerrado."""


def _recordar(clave: tuple, hacer) -> tuple[Casa | None, dict]:
    if clave not in _casas:
        _casas[clave] = hacer()
        while len(_casas) > 4 * MAX_CASAS:
            _casas.popitem(last=False)
    return _casas[clave]


def biblioteca(con: psycopg.Connection, equipo_id, usuario_id) -> str:
    """El lugar donde se guardan los planos subidos sin proyecto. Se crea la primera vez."""
    con.execute("INSERT INTO proyectos (equipo_id, nombre, uso, creado_por) VALUES (%s, 'Base de conocimiento', 'biblioteca', %s) "
                "ON CONFLICT (equipo_id) WHERE uso = 'biblioteca' DO NOTHING", [equipo_id, usuario_id])
    return con.execute("SELECT id FROM proyectos WHERE equipo_id = %s AND uso = 'biblioteca'", [equipo_id]).fetchone()["id"]


def _dichos(con: psycopg.Connection, equipo_id) -> dict[str, str]:
    return {f["clave"]: f["tipo"] for f in con.execute("SELECT clave, tipo FROM simbolos WHERE equipo_id = %s ORDER BY clave", [equipo_id])}


def _planos(con: psycopg.Connection, equipo_id) -> list[dict]:
    """Los planos eléctricos subidos, del más nuevo al más viejo. Los reservados no participan."""
    return con.execute(
        "SELECT a.id, a.proyecto_id, a.nombre_original AS nombre, a.subido AS cuando, NOT a.excluido AS usar, t.estado, t.error, d.miniatura, "
        "d.resultado->>'estado' AS lectura, l.id AS lectura_id FROM archivos a JOIN proyectos p ON p.id = a.proyecto_id "
        "LEFT JOIN LATERAL (SELECT estado, error FROM trabajos WHERE archivo_id = a.id AND tipo IN ('diagnosticar', 'leer') ORDER BY id DESC LIMIT 1) t ON true "
        "LEFT JOIN LATERAL (SELECT resultado, miniatura FROM diagnosticos WHERE archivo_id = a.id ORDER BY id DESC LIMIT 1) d ON true "
        "LEFT JOIN LATERAL (SELECT id FROM lecturas WHERE archivo_id = a.id ORDER BY id DESC LIMIT 1) l ON true "
        "WHERE p.equipo_id = %s AND p.uso IN ('biblioteca', 'patrones') AND a.rol = 'electrico_historico' AND a.reemplazado IS NULL AND p.eliminado IS NULL ORDER BY a.subido DESC, a.id", [equipo_id]).fetchall()


def _entregas(con: psycopg.Connection, equipo_id) -> list[dict]:
    return con.execute(
        "SELECT e.id, e.proyecto_id, p.nombre, e.cuando, NOT e.excluida AS usar, e.revision_id, e.archivo_id, x.id AS aprobacion_id, x.acierto, "
        "t.estado, l.id AS lectura_id, (SELECT miniatura FROM archivos a JOIN diagnosticos d ON d.archivo_id = a.id "
        "WHERE a.proyecto_id = p.id AND a.reemplazado IS NULL AND miniatura IS NOT NULL ORDER BY a.rol, a.subido, d.id DESC LIMIT 1) AS miniatura "
        "FROM entregas e JOIN proyectos p ON p.id = e.proyecto_id "
        "JOIN aprobaciones x ON x.revision_id = e.revision_id AND x.etapa = 'diseno' "
        "LEFT JOIN LATERAL (SELECT estado FROM trabajos WHERE archivo_id = e.archivo_id AND tipo IN ('diagnosticar', 'leer') ORDER BY id DESC LIMIT 1) t ON true "
        "LEFT JOIN LATERAL (SELECT id FROM lecturas WHERE archivo_id = e.archivo_id ORDER BY id DESC LIMIT 1) l ON true "
        "WHERE p.equipo_id = %s AND p.uso = 'operacion' AND e.reabierta IS NULL ORDER BY e.cuando DESC, e.id", [equipo_id]).fetchall()


def _lectura(con: psycopg.Connection, id_: int) -> LecturaElectrica:
    return LecturaElectrica.desde_json(con.execute("SELECT resultado FROM lecturas WHERE id = %s", [id_]).fetchone()["resultado"])


def _casa_de_plano(con: psycopg.Connection, f: dict, dichos: dict[str, str]) -> tuple[Casa | None, dict]:
    if f["lectura_id"] is None:
        return None, {}

    def hacer():
        lectura = _lectura(con, f["lectura_id"])
        casa, resumen = de_plano(str(f["id"]), lectura, dichos)
        faltan, veces = por_reconocer(lectura, tipos_de(lectura, dichos)), Counter(s.forma for s in lectura.simbolos)
        de_ia = [i for i, x in enumerate(lectura.formas) if x.segun == "IA" and x.clave not in dichos]
        lista = lambda cuales: [{**lectura.formas[i].model_dump(include={"clave", "tipo", "trazo", "letras", "descripcion"}), "veces": veces[i]} for i in cuales]  # noqa: E731
        # Lo que ya vio el asistente no se pregunta: queda a la vista por si alguien lo quiere corregir.
        return casa, {**resumen, "costumbres": lectura.costumbres, "desconocidos": [] if lectura.mirada else lista(faltan),
                      "vistos": lista([*de_ia, *faltan]) if lectura.mirada else []}
    return _recordar((f["id"], f["lectura_id"], tuple(dichos.items())), hacer)


def _casa_entregada(con: psycopg.Connection, f: dict, dichos: dict[str, str]) -> tuple[Casa | None, dict]:
    def hacer():
        leer = lambda sql, v: Proyecto.desde_json(con.execute(f"SELECT contenido FROM revisiones WHERE {sql}", v).fetchone()["contenido"])  # noqa: E731
        propuesta = leer("proyecto_id = %s AND numero = %s", [f["proyecto_id"], f["acierto"]["revision_propuesta"]])
        final, retoques = leer("id = %s", [f["revision_id"]]), None
        if f["lectura_id"]:
            retocado = con_retoques(propuesta, final, _lectura(con, f["lectura_id"]), dichos)
            final, retoques = retocado or final, retocado is not None
        return Casa(str(f["proyecto_id"]), propuesta, final), {
            "cuartos": sum(r.tipo.valor is not None for r in final.recintos), "dispositivos": len(final.dispositivos), "retoques": retoques}
    return _recordar((f["id"], f["lectura_id"], tuple(dichos.items())), hacer)


def marca(con: psycopg.Connection, equipo_id) -> tuple:
    """Cambia cuando cambia algo de lo que se aprende."""
    return (tuple(_dichos(con, equipo_id).items()), tuple((f["id"], f["lectura_id"]) for f in _entregas(con, equipo_id) if f["usar"]),
            tuple(f["lectura_id"] for f in _planos(con, equipo_id) if f["usar"] and f["lectura_id"]))


def casas(con: psycopg.Connection, equipo_id) -> tuple[list[Casa], list[dict]]:
    """Las casas de las que se aprende, primero las entregadas, y las entregas que las respaldan."""
    dichos = _dichos(con, equipo_id)
    entregas = [f for f in _entregas(con, equipo_id) if f["usar"]]
    todas = [_casa_entregada(con, f, dichos)[0] for f in entregas]
    todas += [_casa_de_plano(con, f, dichos)[0] for f in _planos(con, equipo_id)[:4 * MAX_CASAS] if f["usar"]]
    # Un edificio repite el mismo apartamento: contaría como varias casas iguales.
    return [c for c in todas if c and not unidades.apartamentos(c.final.recintos)][:MAX_CASAS], entregas


def promedios(con: psycopg.Connection, equipo_id) -> list[dict]:
    """Cuánto se pone por tipo de cuarto en las casas de las que se aprende."""
    return cuentas(casas(con, equipo_id)[0])


def costumbres(con: psycopg.Connection, equipo_id) -> list[list[str]]:
    """Lo que el asistente notó en cada plano de ejemplo, del más nuevo al más viejo."""
    dichos = _dichos(con, equipo_id)
    notas = (_casa_de_plano(con, f, dichos)[1].get("costumbres") for f in _planos(con, equipo_id) if f["usar"])
    return [x for x in notas if x][:MAX_NOTAS]


def ver(con: psycopg.Connection, equipo_id) -> dict:
    dichos, filas, desconocidos, vistos = _dichos(con, equipo_id), [], {}, {}
    for f in _entregas(con, equipo_id):
        _, r = _casa_entregada(con, f, dichos)
        filas.append({"tipo": "entregado", **{k: f[k] for k in ("id", "proyecto_id", "nombre", "cuando", "usar", "miniatura", "estado")},
                      "con_final": f["archivo_id"] is not None, "motivo": None, "error": None, **r})
    for f in _planos(con, equipo_id):
        _, r = _casa_de_plano(con, f, dichos)
        faltan = r.get("desconocidos", [])
        motivo = "sin-dxf" if f["lectura"] == "necesita_dxf" else "ilegible" if f["lectura"] == "ilegible" else r.get("motivo")
        filas.append({"tipo": "subido", **{k: f[k] for k in ("id", "proyecto_id", "nombre", "cuando", "usar", "miniatura", "estado", "error")},
                      "cuartos": r.get("cuartos", 0), "dispositivos": r.get("dispositivos", 0), "motivo": motivo, "parcial": r.get("parcial"), "desconocidos": len(faltan)})
        for juntos, nuevos in ((desconocidos, faltan), (vistos, r.get("vistos", []))) if f["usar"] else ():
            for x in nuevos:
                y = juntos.setdefault(x["clave"], {**x, "veces": 0, "planos": 0})
                y["veces"] += x["veces"]
                y["planos"] += 1
    nombres = {k: t.nombre for k, t in catalogo().tipos.items()}
    listas, _ = casas(con, equipo_id)
    return {"planos": filas, "desconocidos": sorted(desconocidos.values(), key=lambda x: -x["veces"])[:24],
            "vistos": sorted((x for k, x in vistos.items() if k not in desconocidos), key=lambda x: -x["veces"])[:24],
            "dichos": [{"clave": k, "tipo": t} for k, t in dichos.items()], "tipos": nombres, "cuentas": cuentas(listas), "casas": len(listas)}


def decir_simbolo(con: psycopg.Connection, equipo_id, clave: str, tipo: str | None, usuario_id) -> None:
    """Qué es un símbolo. Sin tipo, se olvida lo que se había dicho."""
    if tipo is None:
        con.execute("DELETE FROM simbolos WHERE equipo_id = %s AND clave = %s", [equipo_id, clave])
    elif tipo != "ninguno" and tipo not in catalogo().tipos:
        raise revisiones.CambioInvalido("Ese tipo de símbolo no existe")
    else:
        con.execute("INSERT INTO simbolos (equipo_id, clave, tipo, dicho_por) VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (equipo_id, clave) DO UPDATE SET tipo = excluded.tipo, dicho_por = excluded.dicho_por, cuando = now()",
                    [equipo_id, clave, tipo, usuario_id])
    auditar(con, usuario_id, "simbolo_identificado", equipo_id, clave=clave, tipo=tipo)


def usar_plano(con: psycopg.Connection, equipo_id, archivo_id, usar: bool, usuario_id) -> bool:
    n = con.execute("UPDATE archivos a SET excluido = %s FROM proyectos p WHERE p.id = a.proyecto_id AND a.id = %s AND p.equipo_id = %s "
                    "AND a.rol = 'electrico_historico'", [not usar, archivo_id, equipo_id]).rowcount
    if n:
        auditar(con, usuario_id, "conocimiento_usar", archivo_id, usar=usar)
    return n == 1


def usar_entrega(con: psycopg.Connection, equipo_id, entrega_id, usar: bool, usuario_id) -> bool:
    n = con.execute("UPDATE entregas e SET excluida = %s FROM proyectos p WHERE p.id = e.proyecto_id AND e.id = %s AND p.equipo_id = %s "
                    "AND e.reabierta IS NULL", [not usar, entrega_id, equipo_id]).rowcount
    if n:
        auditar(con, usuario_id, "conocimiento_usar", entrega_id, usar=usar)
    return n == 1


# --- Entregar un proyecto ---

def entrega(con: psycopg.Connection, proyecto_id) -> dict | None:
    return con.execute("SELECT e.id, e.cuando, u.nombre, a.nombre_original AS archivo FROM entregas e JOIN usuarios u ON u.id = e.entregado_por "
                       "LEFT JOIN archivos a ON a.id = e.archivo_id WHERE e.proyecto_id = %s AND e.reabierta IS NULL", [proyecto_id]).fetchone()


def exigir_abierto(con: psycopg.Connection, proyecto_id) -> None:
    """Se llama antes de cada cambio, con el proyecto bloqueado para que no se entregue a la mitad."""
    revisiones.bloquear(con, proyecto_id)
    if entrega(con, proyecto_id):
        raise Entregado


def _aprobada(con: psycopg.Connection, proyecto_id) -> dict:
    """La última revisión, si su instalación está aprobada."""
    r = revisiones.ultima(con, proyecto_id)
    if r is None or revisiones.aprobacion(con, proyecto_id, r["proyecto"], revisiones.DISENO) is None:
        raise revisiones.CambioInvalido("Primero hay que aprobar la instalación")
    return r


def puede_llevar_final(con: psycopg.Connection, proyecto_id) -> None:
    r = _aprobada(con, proyecto_id)
    if len({n.archivo_id for n in r["proyecto"].niveles}) > 1:
        raise revisiones.CambioInvalido("Esta casa tiene varios planos arquitectónicos: todavía no se puede comparar con un solo archivo final")


def entregar(con: psycopg.Connection, proyecto_id, archivo_id, usuario_id) -> None:
    exigir_abierto(con, proyecto_id)
    r = _aprobada(con, proyecto_id)
    if con.execute("SELECT 1 FROM pedidos WHERE proyecto_id = %s AND estado IN ('pendiente', 'en_curso')", [proyecto_id]).fetchone():
        raise revisiones.CambioInvalido("El asistente está trabajando en un cambio. Espere a que termine")
    if archivo_id and not con.execute("SELECT 1 FROM archivos WHERE id = %s AND proyecto_id = %s AND rol = 'entregado' AND reemplazado IS NULL", [archivo_id, proyecto_id]).fetchone():
        raise revisiones.CambioInvalido("Ese archivo no es un plano final de este proyecto")
    # La revisión que lleva la aprobación vigente: la que tiene guardado qué se corrigió.
    fila = con.execute("SELECT revision_id, acierto FROM aprobaciones WHERE proyecto_id = %s AND etapa = 'diseno' "
                       "AND huella = %s ORDER BY id DESC LIMIT 1", [proyecto_id, revisiones.HUELLAS[revisiones.DISENO](r["proyecto"])]).fetchone()
    especial = bool(fila["acierto"].get("especial"))
    con.execute("INSERT INTO entregas (proyecto_id, revision_id, archivo_id, excluida, entregado_por) VALUES (%s, %s, %s, %s, %s)",
                [proyecto_id, fila["revision_id"], archivo_id, especial, usuario_id])
    auditar(con, usuario_id, "proyecto_entregado", proyecto_id, archivo=archivo_id and str(archivo_id))


def reabrir(con: psycopg.Connection, proyecto_id, usuario_id) -> None:
    if not con.execute("UPDATE entregas SET reabierta = now() WHERE proyecto_id = %s AND reabierta IS NULL", [proyecto_id]).rowcount:
        raise revisiones.CambioInvalido("El proyecto no está entregado")
    auditar(con, usuario_id, "proyecto_reabierto", proyecto_id)
