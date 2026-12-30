"""La instalación en la web: proponerla, corregirla y aprobarla."""
import math
from typing import Literal

import psycopg
from pydantic import Field

from electricos import unidades
from electricos.diseno.asentar import TABLERO, asentar, con_diseno, otro_tablero, rutas
from electricos.diseno.catalogo import catalogo, clase
from electricos.diseno.edificio import es_edificio, iguales
from electricos.diseno.propuesta import NoAlcanza, comparar, copiar_a_iguales, proponer, repartir_luces
from electricos.diseno.revisar import revisar
from electricos.flujo import aprender, revisiones
from electricos.flujo.base import auditar
from electricos.modelo import Dato, Dispositivo, Id, Modelo, NoNegativo, Procedencia, Proyecto, Punto


class DispositivoEditado(Modelo):
    id: Id = Field(max_length=60)
    nivel_id: Id
    tipo: str = Field(max_length=40)
    posicion: Punto
    rotacion_grados: float = Field(ge=-360, le=360)
    altura_m: float | None = Field(ge=0, le=6)
    circuito_id: Id | None
    controla: list[Id] = Field(max_length=100)


class TableroEditado(Modelo):
    id: Id = Field(pattern=r"^T([1-9]\d?|(SC|[A-Z])([2-9]|[1-9]\d)?)$", description="T1 es el principal de una casa y TA el del apartamento A; T2 y TA2 cuelgan de ellos.")
    nivel_id: Id
    posicion: Punto
    rotacion_grados: float = Field(ge=-360, le=360)


class Cambios(Modelo):
    """El estado completo de la instalación: lo que no viene se elimina. Es la misma forma que recibirá del agente."""

    base: int = Field(ge=1, description="Número de la revisión sobre la que se trabajó.")
    dispositivos: list[DispositivoEditado] = Field(max_length=2000)
    tableros: list[TableroEditado] = Field(max_length=60)


def tiene(p: Proyecto) -> bool:
    return con_diseno(revisiones.campos_de(p))


def editar(p: Proyecto, c: Cambios, origen: Literal["ingeniero", "propuesto"] = "ingeniero") -> dict:
    campos, antes = revisiones.campos_de(p), {d.id: d for d in p.dispositivos}
    niveles, circuitos, tipos = {n.id for n in p.niveles}, {x.id for x in p.circuitos}, catalogo().tipos
    luces = {d.id for d in c.dispositivos if clase(d.tipo) == "luz"}
    if len({d.id for d in c.dispositivos}) != len(c.dispositivos):
        raise revisiones.CambioInvalido("Hay dispositivos repetidos")
    campos["dispositivos"] = []
    for d in c.dispositivos:
        v = antes.get(d.id)
        if d.tipo not in tipos or d.tipo == TABLERO:
            raise revisiones.CambioInvalido("Ese tipo de dispositivo no existe")
        if d.nivel_id not in niveles or (d.circuito_id and d.circuito_id not in circuitos) or not set(d.controla) <= luces:
            raise revisiones.CambioInvalido("Un dispositivo usa una planta, un circuito o una luz que ya no existe")
        if max(map(abs, d.posicion)) > 10_000:
            raise revisiones.CambioInvalido("Un dispositivo está fuera del plano")
        posicion = tuple(round(x, 3) for x in d.posicion)
        igual = v and (v.nivel_id, v.tipo, v.posicion, v.circuito_id, v.controla, v.altura_m.valor) == (
            d.nivel_id, d.tipo, posicion, d.circuito_id, d.controla, d.altura_m) and math.isclose(v.rotacion_grados % 360, d.rotacion_grados % 360, abs_tol=0.1)
        altura = v.altura_m if v and v.altura_m.valor == d.altura_m else Dato[NoNegativo](
            valor=d.altura_m, estado="revisar" if d.altura_m is None else "propuesto" if d.altura_m == tipos[d.tipo].altura_m or origen == "propuesto" else "confirmado",
            origen="sin definir" if d.altura_m is None else "altura habitual" if d.altura_m == tipos[d.tipo].altura_m else "persona" if origen == "ingeniero" else "asistente")
        campos["dispositivos"].append(v if igual else Dispositivo(
            id=d.id, nivel_id=d.nivel_id, tipo=d.tipo, recinto_id=None, existente=v.existente if v else False, posicion=posicion,
            rotacion_grados=round(d.rotacion_grados % 360, 1), altura_m=altura, circuito_id=d.circuito_id, controla=d.controla,
            procedencia=Procedencia(origen=origen, confianza=None, metodo=v.procedencia.metodo if v else "marcado en la web" if origen == "ingeniero" else "asistente")))
    if any(t.nivel_id not in niveles for t in c.tableros):
        raise revisiones.CambioInvalido("Un tablero está en una planta que ya no existe")
    if len({t.id for t in c.tableros} | {d.id for d in c.dispositivos}) != len(c.tableros) + len(c.dispositivos):
        raise revisiones.CambioInvalido("Hay tableros repetidos")
    if campos["tableros"]:
        habia, pedidos = {t.id: t for t in campos["tableros"]}, {t.id: t for t in sorted(c.tableros, key=lambda t: (len(t.id), t.id))}
        # El de cada vivienda no se elimina: sin lugar, falta ubicarlo.
        campos["tableros"] = [t if t.id == unidades.PANEL else t.model_copy(update={"posicion": None})
                              for t in habia.values() if t.id not in pedidos and t.alimentado_por in (None, unidades.PANEL)]
        for id_, t in pedidos.items():
            lugar = {"nivel_id": t.nivel_id, "posicion": tuple(round(x, 3) for x in t.posicion), "rotacion_grados": round(t.rotacion_grados % 360, 1)}
            if id_ not in habia and unidades.raiz(id_) not in habia:
                raise revisiones.CambioInvalido("Un tablero es de un apartamento que ya no existe")
            campos["tableros"].append(habia[id_].model_copy(update=lugar) if id_ in habia else otro_tablero(id_, *lugar.values(), unidades.raiz(id_)))
        campos["tableros"].sort(key=lambda t: (t.id != unidades.PANEL, unidades.de_tablero(t.id) == unidades.COMUN, unidades.de_tablero(t.id) or "", len(t.id), t.id))
    return campos


def vigente(con: psycopg.Connection, proyecto_id, numero: int) -> dict:
    revisiones.bloquear(con, proyecto_id)
    r = revisiones.ultima(con, proyecto_id)
    if r is None or r["numero"] != numero:
        raise revisiones.Desactualizada
    if revisiones.aprobacion(con, proyecto_id, r["proyecto"]) is None:
        raise revisiones.CambioInvalido("Primero hay que aprobar los cuartos")
    return r


def _propuesta(con: psycopg.Connection, proyecto_id) -> dict | None:
    return con.execute("SELECT numero, contenido FROM revisiones WHERE proyecto_id = %s AND propuesta ORDER BY numero DESC LIMIT 1", [proyecto_id]).fetchone()


def intacta(con: psycopg.Connection, proyecto_id, p: Proyecto) -> bool:
    """Nadie corrigió la última propuesta: se puede rehacer sin perder trabajo. También si todavía no hay ninguna."""
    if not tiene(p):
        return True
    if (fila := _propuesta(con, proyecto_id)) is None:
        return False
    q = Proyecto.desde_json(fila["contenido"])
    # Sin el recinto: volver a dibujar un cuarto no es corregir la instalación.
    lugar = lambda x: ([(d.id, d.tipo, d.nivel_id, d.posicion, d.rotacion_grados, d.altura_m.valor, d.circuito_id, d.controla) for d in x.dispositivos],  # noqa: E731
                       [(t.nivel_id, t.posicion, t.rotacion_grados) for t in x.tableros])
    return lugar(p) == lugar(q)


def proponer_sola(con: psycopg.Connection, proyecto_id, usuario_id) -> None:
    """Al aprobar los recintos sigue sin esperar un clic, salvo que haya correcciones que perder o nada donde ubicar."""
    r = revisiones.ultima(con, proyecto_id)
    if intacta(con, proyecto_id, r["proyecto"]):
        try:
            proponer_nueva(con, proyecto_id, r["numero"], usuario_id)
        except revisiones.CambioInvalido:
            pass  # la página de la instalación explica qué falta


def proponer_nueva(con: psycopg.Connection, proyecto_id, numero: int, usuario_id) -> dict:
    """Reemplaza la instalación que hubiera; las revisiones anteriores se conservan."""
    r = vigente(con, proyecto_id, numero)
    criterios = aprender.de_proyecto(con, proyecto_id)
    campos = proponer(revisiones.campos_de(r["proyecto"]), criterios["criterios"])
    if not campos["tableros"]:
        raise revisiones.CambioInvalido("No hay ningún cuarto cerrado donde ubicar la instalación")
    fila = revisiones.guardar(con, proyecto_id, campos, r, r["avisos"], usuario_id=usuario_id, propuesta=True)
    auditar(con, usuario_id, "diseno_propuesto", proyecto_id, numero=fila["numero"], sha256=fila["sha256"], criterios=criterios["numero"])
    return fila


def guardar(con: psycopg.Connection, proyecto_id, c: Cambios, usuario_id) -> dict:
    r = vigente(con, proyecto_id, c.base)
    if not tiene(r["proyecto"]):
        raise revisiones.CambioInvalido("Primero hay que proponer la instalación")
    campos = asentar(editar(r["proyecto"], c))
    if campos == revisiones.campos_de(r["proyecto"]):
        return r
    fila = revisiones.guardar(con, proyecto_id, campos, r, r["avisos"], usuario_id=usuario_id)
    auditar(con, usuario_id, "diseno_guardado", proyecto_id, numero=fila["numero"], sha256=fila["sha256"])
    return fila


def copiar(con: psycopg.Connection, proyecto_id, numero: int, unidad: str, usuario_id) -> dict:
    """Lo corregido en un apartamento pasa a los que son iguales."""
    r = vigente(con, proyecto_id, numero)
    if not tiene(r["proyecto"]) or unidad not in unidades.apartamentos(r["proyecto"].recintos):
        raise revisiones.CambioInvalido("Ese apartamento no existe")
    campos, puestos = copiar_a_iguales(revisiones.campos_de(r["proyecto"]), unidad)
    if not puestos:
        raise revisiones.CambioInvalido("No hay otro apartamento igual")
    fila = revisiones.guardar(con, proyecto_id, campos, r, r["avisos"], usuario_id=usuario_id)
    auditar(con, usuario_id, "diseno_guardado", proyecto_id, numero=fila["numero"], sha256=fila["sha256"], copiado=[unidad, *puestos])
    return fila


def luces(con: psycopg.Connection, proyecto_id, numero: int, nivel_id: str, cuantos: int, usuario_id, unidad: str | None = None) -> dict:
    """Cambia en cuántos circuitos van las luces de una planta y las reparte de nuevo."""
    r = vigente(con, proyecto_id, numero)
    if not tiene(r["proyecto"]) or nivel_id not in {n.id for n in r["proyecto"].niveles}:
        raise revisiones.CambioInvalido("Primero hay que proponer la instalación")
    try:
        campos = repartir_luces(revisiones.campos_de(r["proyecto"]), nivel_id, cuantos, unidad)
    except NoAlcanza as e:
        raise revisiones.CambioInvalido(str(e)) from None
    fila = revisiones.guardar(con, proyecto_id, campos, r, r["avisos"], usuario_id=usuario_id)
    auditar(con, usuario_id, "diseno_guardado", proyecto_id, numero=fila["numero"], sha256=fila["sha256"], circuitos_luces=cuantos)
    return fila


def pendientes(p: Proyecto) -> list[dict]:
    if not tiene(p):
        return [{"codigo": "sin-diseno", "texto": "Todavía no hay instalación"}]
    return [h for h in revisar(p) if h["bloquea"]]


def _acierto(con: psycopg.Connection, p: Proyecto) -> dict:
    """Qué hubo que corregir de la última propuesta."""
    fila = _propuesta(con, p.proyecto_id)
    return {"revision_propuesta": fila["numero"], **comparar(Proyecto.desde_json(fila["contenido"]), p)}


def aprobar(con: psycopg.Connection, proyecto_id, sha256: str, usuario_id, especial: bool = False) -> None:
    """`especial`: las correcciones de esta casa no sirven para aprender."""
    revisiones.bloquear(con, proyecto_id)
    r = revisiones.ultima(con, proyecto_id)
    if r and revisiones.aprobacion(con, proyecto_id, r["proyecto"]) is None:
        raise revisiones.CambioInvalido("Primero hay que aprobar los cuartos")
    revisiones.registrar(con, proyecto_id, sha256, usuario_id, revisiones.DISENO, pendientes, _acierto, especial=especial)


def resumen(con: psycopg.Connection, proyecto_id, p: Proyecto) -> dict | None:
    """Para la página del proyecto."""
    if not tiene(p):
        return None
    aprobada = revisiones.aprobacion(con, proyecto_id, p, revisiones.DISENO)
    if aprobada:
        aprobada["acierto"].pop("correcciones", None)
    planos = con.execute(
        "SELECT a.id, a.nombre_original, t.estado, t.error FROM archivos a CROSS JOIN LATERAL (SELECT estado, error, revision_id FROM trabajos "
        "WHERE archivo_id = a.id AND tipo = 'electrico' ORDER BY id DESC LIMIT 1) t WHERE a.id = ANY(%s::uuid[]) ORDER BY a.subido, a.id",
        [list({n.archivo_id for n in p.niveles})]).fetchall() if aprobada else []
    return {"dispositivos": len(p.dispositivos), "pendientes": len(pendientes(p)), "aprobacion": aprobada, "planos": planos}


def ver(con: psycopg.Connection, proyecto_id) -> dict | None:
    r = revisiones.ultima(con, proyecto_id)
    if r is None:
        return None
    p = r["proyecto"]
    resultado = {"numero": r["numero"], "sha256": r["sha256"], "recintos_aprobados": revisiones.aprobacion(con, proyecto_id, p) is not None,
                 "propuesto": tiene(p)}
    if not resultado["propuesto"]:
        return resultado
    datos = p.model_dump(mode="json", include={"niveles", "recintos", "aberturas", "muebles", "dispositivos", "tableros"})
    aprobada = revisiones.aprobacion(con, proyecto_id, p, revisiones.DISENO)
    if aprobada:
        aprobada["acierto"].pop("correcciones", None)
    alturas = aprender.de_proyecto(con, proyecto_id)["criterios"].alturas
    valor, de = lambda x: x.valor if x else None, {c.id: c.tablero_id for c in p.circuitos}  # noqa: E731
    grupos = iguales(p)
    return {**resultado, **datos,
            "unidades": [{"id": u, "nombre": unidades.nombre(u), "iguales": [v for g in grupos if u in g for v in g if v != u]}
                         for u in (*unidades.apartamentos(p.recintos), *([unidades.COMUN] if es_edificio(p) else []))],
            "circuitos": [{"id": c.id, "descripcion": c.descripcion, "uso": c.uso, "volts": c.volts, "tablero_id": c.tablero_id, "longitud_m": c.longitud_m.valor,
                           **{k: valor(getattr(p.resultados.circuitos[c.id], k)) for k in ("interruptor_a", "calibre_fase", "caida_pct", "falla_arco")}}
                          for c in p.circuitos],
            "falla_tierra": [i for i, x in p.resultados.dispositivos.items() if valor(x.falla_tierra)],
            "rutas": {c: [(de[c] if a == TABLERO else a, b) for a, b, _ in tramos] for c, tramos in rutas(p).items()},
            "tipos": {k: {**t.model_dump(mode="json"), "altura_m": alturas.get(k, t.altura_m)} for k, t in catalogo().tipos.items()},
            "hallazgos": [{k: h[k] for k in ("codigo", "texto", "objetos", "nivel_id", "bloquea")} for h in revisar(p)],
            "aprobacion": aprobada}
