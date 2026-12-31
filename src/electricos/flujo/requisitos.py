"""Los datos eléctricos que completa una persona: equipos, conductores y servicio.

Lo que la persona deja vacío se guarda vacío. El cálculo usa entonces un valor habitual y lo dice.
"""
from typing import Annotated, Literal

import psycopg
from pydantic import Field

from electricos.diseno.propuesta import proponer
from electricos.flujo import aprender, diseno, revisiones
from electricos.flujo.base import auditar
from electricos.modelo import Condiciones, Dato, Equipo, Id, Modelo, Positivo, Proporcion, Proyecto, Requisitos, Tension

SIN_DEFINIR = "sin definir"
SIN_RESPUESTA = "sin respuesta de la persona"

# Tipo de equipo -> mueble del plano que lo sugiere. Es solo una pista: una cocina puede ser de gas.
EQUIPOS: dict[str, str | None] = {
    "cocina": "cocina", "horno": None, "extractor": None, "refrigeradora": "refrigeradora", "congelador": None, "microondas": None,
    "lavaplatos": None, "triturador": None, "lavadora": "lavadora", "secadora": "secadora", "calentador-paso": None,
    "tanque-agua-caliente": None, "ducha-electrica": None, "aire-acondicionado": None, "bomba-agua": None, "porton": None,
    "otro": None}
FUERA_DE_ALCANCE = ("paneles-solares", "cargador-vehiculo", "generador", "trifasico", "piscina")


# Los límites solo atrapan errores de digitación; no son criterios de diseño.
class CondicionesEditadas(Modelo):
    material_conductor: Literal["cobre", "aluminio"] | None
    aislamiento: Annotated[str, Field(min_length=1, max_length=40, pattern=r"\S")] | None
    temperatura_ambiente_c: Annotated[float, Field(ge=-10, le=70)] | None
    canalizacion: Annotated[str, Field(min_length=1, max_length=40, pattern=r"\S")] | None
    caida_maxima_pct: Annotated[float, Field(gt=0, le=20)] | None
    factor_potencia: Annotated[float, Field(ge=0.1, le=1)] | None
    material_acometida: Literal["cobre", "aluminio"] | None = None
    aislamiento_acometida: Annotated[str, Field(min_length=1, max_length=40, pattern=r"\S")] | None = None


class EquipoEditado(Modelo):
    id: Id
    tipo: str = Field(max_length=40)
    recinto_id: Id | None
    carga_w: Annotated[float, Field(ge=1, le=100_000)] | None
    volts: Tension | None
    con_neutro: bool | None


class Cambios(Modelo):
    base: int = Field(ge=1, description="Número de la revisión sobre la que se trabajó.")
    corriente_cortocircuito_a: Annotated[float, Field(ge=100, le=200_000)] | None
    condiciones: CondicionesEditadas
    tipo_vivienda: Literal["casa", "apartamento"] = "casa"
    equipos: list[EquipoEditado] = Field(max_length=100)
    fuera_de_alcance: list[Literal[FUERA_DE_ALCANCE]] = Field(max_length=len(FUERA_DE_ALCANCE))


_TIPOS = {"material_conductor": str, "aislamiento": str, "temperatura_ambiente_c": float, "canalizacion": str,
          "caida_maxima_pct": Positivo, "factor_potencia": Proporcion,
          "material_acometida": str, "aislamiento_acometida": str}

OPCIONALES = ("material_acometida", "aislamiento_acometida")  # vacíos son iguales a los de los circuitos


def _dato(t, valor, antes: Dato | None = None) -> Dato:
    if valor is None:
        return Dato[t](valor=None, estado="revisar", origen=SIN_RESPUESTA)
    if antes is not None and antes.valor == valor:
        return antes
    return Dato[t](valor=valor, estado="confirmado", origen="persona")


def editar(p: Proyecto, c: Cambios) -> Requisitos:
    recintos, antes = {r.id for r in p.recintos}, {e.id: e for e in p.requisitos.equipos}
    equipos = []
    for e in c.equipos:
        v = antes.get(e.id)
        if e.tipo not in EQUIPOS and not (v and v.tipo == e.tipo):
            raise revisiones.CambioInvalido("Ese tipo de equipo no existe")
        if e.recinto_id is not None and e.recinto_id not in recintos:
            raise revisiones.CambioInvalido("Un equipo está en un cuarto que ya no existe")
        neutro = (Dato[bool](valor=True, estado="confirmado", origen="120 V siempre usa neutro") if e.volts == 120
                  else _dato(bool, e.con_neutro, v and v.con_neutro))
        equipos.append(Equipo(id=e.id, tipo=e.tipo, recinto_id=e.recinto_id, carga_w=_dato(Positivo, e.carga_w, v and v.carga_w),
                              volts=_dato(Tension, e.volts, v and v.volts), con_neutro=neutro))
    if len({e.id for e in equipos}) != len(equipos):
        raise revisiones.CambioInvalido("Hay equipos repetidos")
    r = p.requisitos
    return Requisitos(
        servicio=r.servicio.model_copy(update={"corriente_cortocircuito_a": _dato(
            Positivo, c.corriente_cortocircuito_a, r.servicio.corriente_cortocircuito_a)}),
        condiciones=Condiciones(**{k: _dato(t, _limpio(getattr(c.condiciones, k)), getattr(r.condiciones, k)) for k, t in _TIPOS.items()}),
        tipo_vivienda=c.tipo_vivienda, equipos=equipos, fuera_de_alcance=[x for x in FUERA_DE_ALCANCE if x in c.fuera_de_alcance])


def _limpio(v):
    return v.strip() if isinstance(v, str) else v


def completados(p: Proyecto) -> bool:
    """Una persona ya pasó por el formulario, aunque dejara datos vacíos."""
    return p.requisitos.condiciones.material_conductor.origen != SIN_DEFINIR


def pendientes(p: Proyecto) -> list[dict]:
    """Lo que saldrá como "revisar". No impide avanzar."""
    r = p.requisitos
    lista = [{"campo": k, "equipo": None} for k in _TIPOS if k not in OPCIONALES and getattr(r.condiciones, k).valor is None]
    if r.servicio.corriente_cortocircuito_a.valor is None:
        lista.append({"campo": "corriente_cortocircuito_a", "equipo": None})
    for e in r.equipos:
        lista += [{"campo": k, "equipo": e.id} for k in ("carga_w", "volts", "con_neutro") if getattr(e, k).valor is None]
        if e.recinto_id is None:
            lista.append({"campo": "recinto_id", "equipo": e.id})
    return lista


def sugeridos(p: Proyecto) -> list[dict]:
    """Equipos dibujados en el plano que todavía no están en la lista."""
    puestos = {(e.tipo, e.recinto_id) for e in p.requisitos.equipos}
    vistos = {(t, m.recinto_id) for m in p.muebles for t, mueble in EQUIPOS.items() if mueble == m.tipo and m.recinto_id}
    return [{"tipo": t, "recinto_id": r} for t, r in sorted(vistos - puestos)]


def del_equipo(con: psycopg.Connection, proyecto_id) -> dict | None:
    """Las condiciones del último proyecto del mismo equipo de trabajo, para no escribirlas en cada casa."""
    filas = con.execute(
        "SELECT o.nombre, r.contenido FROM proyectos p JOIN proyectos o ON o.equipo_id = p.equipo_id AND o.id <> p.id "
        "AND o.uso = 'operacion' AND o.eliminado IS NULL CROSS JOIN LATERAL (SELECT contenido, creada FROM revisiones WHERE proyecto_id = o.id "
        "ORDER BY numero DESC LIMIT 1) r WHERE p.id = %s ORDER BY r.creada DESC LIMIT 20", [proyecto_id])
    for f in filas:
        otro = Proyecto.desde_json(f["contenido"])
        if completados(otro):
            return {"proyecto": f["nombre"], "condiciones": {k: getattr(otro.requisitos.condiciones, k).valor for k in _TIPOS}}
    return None


def ver(con: psycopg.Connection, proyecto_id) -> dict | None:
    r = revisiones.ultima(con, proyecto_id)
    if r is None:
        return None
    p = r["proyecto"]
    return {"numero": r["numero"], **p.requisitos.model_dump(mode="json"), "completados": completados(p),
            "aprobados": revisiones.aprobacion(con, proyecto_id, p) is not None,
            "sugeridos": sugeridos(p), "tipos": list(EQUIPOS), "alcance": list(FUERA_DE_ALCANCE),
            "recintos": [{"id": x.id, "tipo": x.tipo.valor, "nivel_id": x.nivel_id, "unidad": x.unidad.valor} for x in p.recintos],
            "niveles": [{"id": n.id, "nombre": n.nombre} for n in p.niveles],
            "anterior": None if completados(p) else del_equipo(con, proyecto_id)}


def guardar(con: psycopg.Connection, proyecto_id, c: Cambios, usuario_id) -> dict:
    revisiones.bloquear(con, proyecto_id)
    anterior = revisiones.ultima(con, proyecto_id)
    if anterior is None or anterior["numero"] != c.base:
        raise revisiones.Desactualizada
    p = anterior["proyecto"]
    if revisiones.aprobacion(con, proyecto_id, p) is None:
        raise revisiones.CambioInvalido("Primero hay que aprobar los cuartos")
    nuevos = editar(p, c)
    if nuevos == p.requisitos:
        return anterior
    campos, sola = {**revisiones.campos_de(p), "requisitos": nuevos}, diseno.tiene(p) and diseno.intacta(con, proyecto_id, p)
    if sola:  # nadie la corrigió: se ubica otra vez con los datos nuevos
        campos = proponer(campos, aprender.de_proyecto(con, proyecto_id)["criterios"])
    fila = revisiones.guardar(con, proyecto_id, campos, anterior, anterior["avisos"], usuario_id=usuario_id, propuesta=sola)
    auditar(con, usuario_id, "requisitos_guardados", proyecto_id, numero=fila["numero"], sha256=fila["sha256"])
    return fila
