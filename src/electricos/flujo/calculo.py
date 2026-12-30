"""El cálculo de la última revisión, listo para mostrar. No guarda nada: con los mismos datos da lo mismo."""
import psycopg

from electricos.calc.base import circuitos_base
from electricos.calc.motor import calcular
from electricos.calc.reglas import NORMA, cargar
from electricos.diseno.asentar import con_diseno, sin_ubicar
from electricos.diseno.edificio import es_edificio
from electricos.flujo import revisiones
from electricos.modelo import Proyecto


def de_proyecto(p: Proyecto) -> dict:
    b = circuitos_base(p)
    if disenado := con_diseno(revisiones.campos_de(p)):  # manda lo guardado: es lo que sale en el plano
        b.tableros, b.circuitos, resultados, validaciones = p.tableros, p.circuitos, p.resultados, p.validaciones
    else:
        if es_edificio(p):
            b.tableros, b.circuitos = sin_ubicar(revisiones.campos_de(p))
        resultados, validaciones = calcular(p.requisitos.servicio, b.condiciones, b.tableros, b.circuitos)
    usadas = {r for x in (*resultados.tableros.values(), *resultados.circuitos.values()) for _, v in x if v for r in v.reglas}
    usadas |= {v.regla_id for v in validaciones} | {"carga-general"}
    return {
        "disenado": disenado, "norma": NORMA.edicion, "area_m2": round(b.area_m2, 1), "supuestos": {k: getattr(b.condiciones, k).valor for k in b.supuestos},
        "avisos": b.avisos, "fuera_de_alcance": p.requisitos.fuera_de_alcance,
        "tableros": [{**t.model_dump(mode="json"), "resultados": resultados.tableros[t.id].model_dump(mode="json")} for t in b.tableros],
        "circuitos": [{**c.model_dump(mode="json"), "resultados": resultados.circuitos[c.id].model_dump(mode="json")} for c in b.circuitos],
        "validaciones": [v.model_dump(mode="json") for v in validaciones],
        "reglas": [r.model_dump(mode="json", include={"id", "norma", "edicion", "articulo", "descripcion", "estado"})
                   for r in cargar().por_id.values() if r.id in usadas]}


def ver(con: psycopg.Connection, proyecto_id) -> dict | None:
    r = revisiones.ultima(con, proyecto_id)
    if r is None:
        return None
    if revisiones.aprobacion(con, proyecto_id, r["proyecto"]) is None:
        return {"numero": r["numero"], "aprobados": False}
    return {"numero": r["numero"], "aprobados": True, **de_proyecto(r["proyecto"])}
