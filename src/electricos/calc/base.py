"""Primer cuadro de circuitos de una vivienda, antes de ubicar dispositivos.

Sale de los recintos, los equipos y los circuitos mínimos del reglamento. Lo que falta se supone de forma visible: un
supuesto queda como "propuesto" y su resultado nunca es firme.
"""
import math
from collections import Counter
from dataclasses import dataclass, field

import shapely
from shapely import Polygon

from electricos.calc.reglas import Reglas, cargar
from electricos.modelo import Circuito, Condiciones, Dato, Equipo, Positivo, Proporcion, Proyecto, Tablero

HABITUALES = {"material_conductor": (str, "cobre"), "aislamiento": (str, "THHN/THWN-2"), "temperatura_ambiente_c": (float, 30.0),
              "canalizacion": (str, "PVC"), "caida_maxima_pct": (Positivo, 3.0), "factor_potencia": (Proporcion, 1.0)}
MURO = 0.15  # m: cierra el hueco entre recintos y agrega el espesor exterior
USOS = {"cocina": "cocina", "horno": "cocina", "secadora": "secadora", "aire-acondicionado": "climatizacion", "bomba-agua": "motor",
        "porton": "motor", "refrigeradora": "incluida", "calentador-paso": "calentador", "tanque-agua-caliente": "calentador",
        "ducha-electrica": "calentador"}
NOMBRES = {"bomba-agua": "Bomba de agua", "porton": "Portón eléctrico", "calentador-paso": "Calentador de paso", "tanque-agua-caliente":
           "Tanque de agua caliente", "ducha-electrica": "Ducha eléctrica", "otro": "Otro equipo"}
CONTINUOS = ("tanque-agua-caliente",)
PREVISTA = "prevista-"  # equipo_id de un circuito que espera a su equipo


@dataclass
class Base:
    condiciones: Condiciones
    tableros: list[Tablero]
    circuitos: list[Circuito]
    area_m2: float
    supuestos: list[str]  # campos de las condiciones
    avisos: list[dict] = field(default_factory=list)


def con_supuestos(c: Condiciones) -> tuple[Condiciones, list[str]]:
    vacios = [k for k in HABITUALES if getattr(c, k).valor is None]
    puestos = {k: (t, v) for k, (t, v) in HABITUALES.items() if k in vacios}
    # La acometida tiene su propio material habitual. Si la persona pidió cobre, el aislamiento es el de los circuitos.
    a = cargar().por_id["criterio-acometida"].parametros
    if c.material_acometida.valor is None:
        puestos["material_acometida"] = str, a["material"]
    if c.aislamiento_acometida.valor is None and c.material_acometida.valor in (None, a["material"]):
        puestos["aislamiento_acometida"] = str, a["aislamiento"]
    return c.model_copy(update={k: Dato[t](valor=v, estado="propuesto", origen="supuesto habitual") for k, (t, v) in puestos.items()}), vacios


def area_construida(p: Proyecto, excluidos: list[str]) -> float:
    """Por fuera de los muros, sin cocheras ni espacios abiertos."""
    total = 0.0
    for n in p.niveles:
        formas = [Polygon(r.poligono) for r in p.recintos
                  if r.nivel_id == n.id and not r.exterior.valor and r.tipo.valor not in excluidos]
        total += shapely.union_all(formas).buffer(2 * MURO, join_style="mitre").buffer(-MURO, join_style="mitre").area if formas else 0
    return total


def area_por_planta(p) -> dict[str, float]:
    """Lo que hay que iluminar en cada planta, de abajo hacia arriba: los cuartos bajo techo, cochera incluida."""
    areas = {n.id: sum(Polygon(r.poligono).area for r in p.recintos if r.nivel_id == n.id and not r.exterior.valor) for n in p.niveles}
    return {k: v for k, v in areas.items() if v}


def _prop[T](t: type[T], valor, origen: str) -> Dato:
    return Dato[t](valor=valor, estado="propuesto" if valor is not None else "revisar", origen=origen)


def circuitos_base(p: Proyecto, reglas: Reglas | None = None, hay: dict[str, int] | None = None) -> Base:
    """`hay` son los circuitos que ya tiene la instalación, por uso (y cada prevista por su nombre): un criterio nuevo no le agrega
    circuitos vacíos."""
    r = reglas or cargar()
    minimos, general = r.por_id["circuitos-minimos"].parametros, r.por_id["carga-general"].parametros
    condiciones, supuestos = con_supuestos(p.requisitos.condiciones)
    area = area_construida(p, general["excluidos"])
    b = Base(condiciones, [], [], area, supuestos)
    if not area:
        b.avisos.append({"codigo": "sin-area", "equipo": None})
        return b
    nuevos, agregar = _empezar(b, p)
    con_neutro, sin_neutro = CON_NEUTRO, _prop(bool, False, "carga de 240 V")
    reglamento = "circuitos mínimos del reglamento"

    # La carga por área es de luces y tomacorrientes juntos: se reparte igual entre todos sus circuitos.
    va = area * general["va_por_m2"]
    cuantos = max(minimos["cantidad"]["iluminacion"] + minimos["cantidad"]["general"], math.ceil(va / general["va_por_circuito"] - 1e-9))
    plantas, hay = area_por_planta(p), hay or {}
    casa, nuevo = r.por_id["criterio-casa"].parametros, not {*hay} - {"iluminacion"}
    es_casa = p.requisitos.tipo_vivienda == "casa" and not getattr(p, "unidad", None)
    para_luz = min(max(minimos["cantidad"]["iluminacion"], cuantos // 4), cuantos - minimos["cantidad"]["general"])
    # Las luces se reparten en más circuitos por planta, pero entre todos llevan la misma carga.
    de_luz = max(para_luz, hay.get("iluminacion") or sum(math.ceil(a / r.valor("criterio-circuitos", "luces_cada_m2") - 1e-9) for a in plantas.values()))
    de_toma = max(cuantos - para_luz, hay.get("general") or max(len(plantas), casa["generales"] if es_casa else 1))
    for uso, nombre, n, parte in (("iluminacion", "Iluminación", de_luz, para_luz), ("general", "Tomacorrientes generales", de_toma, cuantos - para_luz)):
        for i in range(n):
            agregar(f"{nombre} {i + 1}" if n > 1 else nombre, uso, _prop(Positivo, round(va * parte / cuantos / n, 1), "área construida"), 120, con_neutro)
    for uso, nombre in (("tomas-cocina", "Tomacorrientes de cocina"), ("lavanderia", "Lavandería"), ("bano", "Baños")):
        n = minimos["cantidad"][uso]
        if uso == "bano":  # uno por planta con baños
            por_planta = Counter(x.nivel_id for x in p.recintos if x.tipo.valor == "bano").values()
            n = hay.get(uso) or max(n, sum(math.ceil(k / casa["banos_por_circuito"]) if es_casa else 1 for k in por_planta))
            cuantos_banos = max(1, sum(x.tipo.valor == "bano" for x in p.recintos))
            carga = _prop(Positivo, round(r.valor("criterio-bano", "va") * cuantos_banos / n, 1), "carga habitual")
        else:
            carga = _prop(Positivo, minimos["carga_va"][uso], reglamento)
            if uso == "tomas-cocina":
                n = max(n, hay.get(uso) or (casa["tomas_cocina"] if es_casa else 0))
        for i in range(n):
            agregar(f"{nombre} {i + 1}" if n > 1 else nombre, uso, carga, 120, con_neutro)

    if p.requisitos.tipo_vivienda == "apartamento":
        agregar("Detectores de humo", "humo", _prop(Positivo, r.valor("detectores-humo", "carga_va"), "carga habitual"), 120, con_neutro)

    # Cocina y calentador van siempre. Si la persona indicó el equipo, manda su placa cuando supera el mínimo.
    equipos = list(p.requisitos.equipos)
    for uso, tipos, nombre, neutro in (("cocina", ("cocina",), "Cocina eléctrica", _prop(bool, True, "uso habitual")),
                                       ("calentador", ("calentador-paso", "tanque-agua-caliente", "ducha-electrica"), "Calentador de agua", sin_neutro)):
        piso = minimos["carga_va"][uso]
        propio = max((e for e in equipos if e.tipo in tipos and e.volts.valor != 120), key=lambda e: e.carga_w.valor or 0, default=None)
        if propio:
            equipos.remove(propio)
        cumple = propio is not None and (propio.carga_w.valor or 0) >= piso
        agregar(nombre, uso, propio.carga_w if cumple else _prop(Positivo, piso, reglamento), 240,
                propio.con_neutro if propio and propio.con_neutro.valor is not None else neutro,
                propio is not None and propio.tipo in CONTINUOS, propio and propio.id)
    for e in equipos:
        _equipo(e, b, agregar)
    # Lo que la oficina agrega en una casa. Lo que ya está instalado se queda aunque cambien los datos o los cuartos.
    tipos, muebles, casa_nueva = {x.tipo.valor for x in p.recintos}, {m.tipo for m in getattr(p, "muebles", ())}, es_casa and nuevo
    if hay.get("exteriores") or casa_nueva:
        agregar("Tomacorrientes exteriores", "exteriores", _prop(Positivo, float(casa["exteriores_va"]), "carga habitual"), 120, con_neutro)
    if not any(e.tipo == "secadora" for e in p.requisitos.equipos) and (
            hay.get("secadora") or casa_nueva and ("cuarto-pilas" in tipos or muebles & {"lavadora", "secadora"})):
        agregar("Secadora", "secadora", _prop(Positivo, float(casa["secadora_w"]), "carga habitual"), 240, _prop(bool, True, "uso habitual"))
    for id_, cual in previstas(p, r, hay, casa_nueva):
        agregar(cual["nombre"], "prevista", _prop(Positivo, None, "se conoce al comprar el equipo"), 240, _prop(bool, cual["neutro"], "uso habitual"), equipo=id_)
    return _terminar(b, nuevos)


def dormitorios(p) -> list:
    """Del más grande al más pequeño."""
    return sorted((x for x in p.recintos if x.tipo.valor == "dormitorio"), key=lambda x: (-round(Polygon(x.poligono).area, 1), x.id))


def previstas(p, r: Reglas, hay: dict[str, int], nuevo: bool) -> list[tuple[str, dict]]:
    """Los circuitos que quedan listos para un equipo futuro. El equipo que ya se declaró toma el lugar de su prevista."""
    c, lista = r.por_id["criterio-previstas"].parametros, []
    equipos, cuartos = [e for e in p.requisitos.equipos], dormitorios(p)
    if (nuevo or hay.get(f"{PREVISTA}horno")) and not any(e.tipo == "horno" for e in equipos):
        lista.append((f"{PREVISTA}horno", c["horno"]))
    con_aire = [e.recinto_id for e in equipos if e.tipo == "aire-acondicionado"]
    aires = list(range(1, min(c["aire"]["cantidad"], len(cuartos)) + 1)) if nuevo else sorted(int(k.rsplit("-", 1)[1]) for k in hay if k.startswith(f"{PREVISTA}aire-"))
    suyos = {i: cuartos[i - 1].id if i <= len(cuartos) else None for i in aires}
    for id_ in con_aire:  # primero la de ese cuarto; si no tiene, la última
        if aires:
            aires.remove(next((i for i in aires if suyos[i] == id_), aires[0] if id_ is None else aires[-1]))
    lista += [(f"{PREVISTA}aire-{i}", {**c["aire"], "nombre": f"{c['aire']['nombre']}, dormitorio {i}"}) for i in aires]
    if hay.get(f"{PREVISTA}cargador") or nuevo and any(x.tipo.valor == "cochera" for x in p.recintos):
        lista.append((f"{PREVISTA}cargador", c["cargador"]))
    return lista


CON_NEUTRO = _prop(bool, True, "120 V siempre usa neutro")


def _empezar(b: Base, p):
    b.tableros.append(Tablero(id="T1", nivel_id=p.niveles[0].id, posicion=None, alimentado_por=None,
                              longitud_alimentador_m=_prop(Positivo, None, "se conoce al ubicar el tablero"),
                              con_neutro=_prop(bool, True, "servicio de tres hilos")))
    nuevos: list[dict] = []

    def agregar(descripcion: str, uso: str, carga: Dato, volts: int, neutro: Dato, continua: bool = False, equipo: str | None = None):
        nuevos.append(dict(tablero_id="T1", descripcion=descripcion, uso=uso, carga_w=carga, volts=volts, con_neutro=neutro, equipo_id=equipo,
                           continua=_prop(bool, continua, "según el tipo de carga"),
                           longitud_m=_prop(Positivo, None, "se conoce al ubicar los dispositivos")))
    return nuevos, agregar


def _terminar(b: Base, nuevos: list[dict]) -> Base:
    # Primero las de 240 V; las de 120 V se reparten de mayor a menor en la fase menos cargada.
    suma, fases = {"A": 0.0, "B": 0.0}, {}
    for i in sorted((i for i, c in enumerate(nuevos) if c["volts"] == 120), key=lambda i: -(nuevos[i]["carga_w"].valor or 0)):
        fase = min(suma, key=suma.get)
        fases[i] = [fase]
        suma[fase] += nuevos[i]["carga_w"].valor or 0
    b.circuitos = [Circuito(id=f"C{i + 1}", fases=fases.get(i, ["A", "B"]), **c) for i, c in enumerate(nuevos)]
    return b


def circuitos_comunes(p, reglas: Reglas | None = None, hay: dict[str, int] | None = None) -> Base:
    """Los de pasillos, gradas y parqueo de un edificio. Su carga sale de lo que se ubicó: no hay mínimos como en una vivienda."""
    r, hay = reglas or cargar(), hay or {}
    c, vatios = r.por_id["criterio-edificio"].parametros, r.valor("criterio-aparatos", "luces_w")
    condiciones, supuestos = con_supuestos(p.requisitos.condiciones)
    b = Base(condiciones, [], [], area_construida(p, r.valor("carga-general", "excluidos")), supuestos)
    nuevos, agregar = _empezar(b, p)
    if luces := sum(vatios.get(d.tipo, 0) for d in p.dispositivos):
        n = hay.get("iluminacion") or max(1, sum(math.ceil(a / r.valor("criterio-circuitos", "luces_cada_m2") - 1e-9) for a in area_por_planta(p).values()))
        for i in range(n):
            agregar(f"Iluminación de áreas comunes{f' {i + 1}' if n > 1 else ''}", "iluminacion", _prop(Positivo, round(luces / n, 1), "luminarias ubicadas"), 120, CON_NEUTRO, True)
    if tomas := sum(d.tipo.startswith("toma") and d.tipo != "toma-240" and d.procedencia.metodo != "equipo" for d in p.dispositivos):
        n = hay.get("general") or math.ceil(tomas / c["tomas_por_circuito"])
        for i in range(n):
            agregar(f"Tomacorrientes de áreas comunes{f' {i + 1}' if n > 1 else ''}", "general",
                    _prop(Positivo, float(max(c["tomas_min_w"], round(tomas * c["toma_va"] / n, 1))), "tomacorrientes ubicados"), 120, CON_NEUTRO)
    for e in p.requisitos.equipos:
        _equipo(e, b, agregar)
    return _terminar(b, nuevos)


def _equipo(e: Equipo, b: Base, agregar) -> None:
    if e.tipo == "lavadora" and e.volts.valor != 240:
        return  # usa el circuito de lavandería
    if e.volts.valor is None:
        b.avisos.append({"codigo": "sin-tension", "equipo": e.tipo})
        return
    uso = USOS.get(e.tipo, "fijo")
    if uso == "incluida" and e.volts.valor == 240:
        uso = "fijo"
    agregar(NOMBRES.get(e.tipo) or e.tipo.replace("-", " ").capitalize(), uso, e.carga_w, e.volts.valor, e.con_neutro, e.tipo in CONTINUOS, e.id)
