"""Deja coherente todo lo que depende de la ubicación: circuitos, recorridos, longitudes, cálculo y validaciones.

Se ejecuta antes de guardar cada revisión, así el plano, los cuadros y el JSON salen siempre de lo mismo.
"""
import math
from collections import Counter
from types import SimpleNamespace

from electricos import unidades
from electricos.calc.base import circuitos_base, circuitos_comunes, con_supuestos
from electricos.calc.motor import BIEN, calcular
from electricos.calc.reglas import Reglas, cargar
from electricos.diseno.catalogo import CON_CIRCUITO, catalogo, clase
from electricos.diseno.edificio import devolver, es_apartamento, es_edificio, panel, recortar
from electricos.diseno.paredes import recinto_de
from electricos.modelo import (Circuito, Dato, Dispositivo, Positivo, Punto, Resultados, ResultadosDispositivo, Tablero)

CIELO = 2.6  # m: altura habitual por donde suben y bajan los tubos
PLANTA = 3.0  # m entre una planta y la siguiente
TABLERO = "tablero"
SUPUESTA = "distancia supuesta hasta el medidor"  # de dónde sale la longitud de la acometida si no está ubicado


def con_diseno(campos: dict) -> bool:
    return bool(campos["dispositivos"] or any(t.posicion for t in campos["tableros"]))


def _es_opcional(c: Circuito) -> bool:
    """Los que la oficina agrega por costumbre: si la persona quita sus salidas, sobran."""
    return c.uso in ("exteriores", "prevista") or c.uso == "secadora" and c.equipo_id is None


def circuitos_de(campos: dict, de_luz: int | None = None) -> tuple[list[Tablero], list[Circuito], list[Circuito]]:
    """Los circuitos que tocan con los datos actuales. Uno que ya existía conserva su id. El tercero son los nuevos.
    `de_luz` pide cuántos son de iluminación; el cálculo puede exigir más."""
    calcula = circuitos_comunes if campos.get("unidad") == unidades.COMUN else circuitos_base
    con_salida = {d.circuito_id for d in campos["dispositivos"]}
    hay = Counter(c.equipo_id if c.uso == "prevista" else c.uso for c in campos["circuitos"] if c.id in con_salida or not _es_opcional(c))
    base = calcula(SimpleNamespace(**campos), hay=hay | Counter({"iluminacion": de_luz} if de_luz else {}))

    def con_clave(cs: list[Circuito]) -> dict[tuple, Circuito]:
        cuenta, mapa = {}, {}
        for c in cs:
            k = (c.uso, None if c.uso in ("cocina", "calentador") else c.equipo_id)
            cuenta[k] = cuenta.get(k, 0) + 1
            mapa[(*k, cuenta[k])] = c
        return mapa
    viejos = {k: c.id for k, c in con_clave(campos["circuitos"]).items()}
    libres = (f"C{i}" for i in range(1, 10_000) if f"C{i}" not in viejos.values())
    circuitos, nuevos = [], []
    for k, c in con_clave(base.circuitos).items():
        c = c.model_copy(update={"id": viejos.get(k) or next(libres)})
        circuitos.append(c)
        if k not in viejos:
            nuevos.append(c)
    puestos = {t.id: t for t in campos["tableros"]}
    tableros = [t.model_copy(update={k: getattr(puestos[t.id], k) for k in ("nivel_id", "posicion", "rotacion_grados")})
                if t.id in puestos else t for t in base.tableros]
    if tableros:  # los de otras plantas cuelgan del principal; uno sin lugar es uno que se quitó
        tableros += [t for t in campos["tableros"] if t.id != tableros[0].id and t.posicion]
    return tableros, circuitos, nuevos


def otro_tablero(id_: str, nivel: str, posicion: Punto, giro: float, de: str) -> Tablero:
    return Tablero(id=id_, nivel_id=nivel, posicion=posicion, rotacion_grados=giro, alimentado_por=de,
                   longitud_alimentador_m=Dato[Positivo](valor=None, estado="revisar", origen="se conoce al ubicar los tableros"),
                   con_neutro=Dato[bool](valor=True, estado="propuesto", origen="alimentador de cuatro hilos"))


def _repartir(p) -> list[Circuito]:
    """Cada circuito sale del tablero de la planta donde tiene más salidas, y las fases se equilibran en cada tablero."""
    if len(p.tableros) < 2:
        return [c.model_copy(update={"tablero_id": t.id}) for t in p.tableros for c in p.circuitos]
    principal, salidas = p.tableros[0], {}
    for d in p.dispositivos:
        if d.circuito_id and clase(d.tipo) in CON_CIRCUITO:
            salidas.setdefault(d.circuito_id, []).append(d)

    def de(c: Circuito) -> str:
        suyas = salidas.get(c.id)
        if not suyas:
            return principal.id
        cuenta = Counter(d.nivel_id for d in suyas)
        planta = max(cuenta, key=lambda k: (cuenta[k], k == principal.nivel_id, k))
        cerca = [t for t in p.tableros if t.nivel_id == planta and t.posicion]
        return min(cerca, key=lambda t: sum(_recto(t.posicion, d.posicion) for d in suyas if d.nivel_id == planta), default=principal).id
    lugar = {c.id: de(c) for c in p.circuitos}
    total, fases = {"A": 0.0, "B": 0.0}, {}
    for t in reversed(p.tableros):  # el principal al final: compensa lo que sumen los demás
        suma = dict(total) if t is principal else {"A": 0.0, "B": 0.0}
        for c in sorted((c for c in p.circuitos if lugar[c.id] == t.id and c.volts == 120), key=lambda c: -(c.carga_w.valor or 0)):
            f = min(suma, key=suma.get)
            fases[c.id] = [f]
            suma[f] += c.carga_w.valor or 0
            total[f] += c.carga_w.valor or 0
    return [c.model_copy(update={"tablero_id": lugar[c.id], "fases": fases.get(c.id, c.fases)}) for c in p.circuitos]


def espacios(p, t: Tablero) -> dict[str, list[int]]:
    """Los primeros espacios de un tablero son para alimentar a los que cuelgan de él."""
    hijos = [x.id for x in p.tableros if x.alimentado_por == t.id]
    return {id_: [i := 4 * (k // 2) + k % 2 + 1, i + 2] for k, id_ in enumerate(hijos)}


def altura(d: Dispositivo) -> float:
    """Altura para medir la bajada. Sin dato, una salida de pared se cuenta hasta el piso, que es lo más largo."""
    t = catalogo().tipos.get(d.tipo)
    return d.altura_m.valor if d.altura_m.valor is not None else 0.0 if t and t.muro else CIELO


def _recto(a: Punto, b: Punto) -> float:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def rutas(p) -> dict[str, list[tuple[str, str, float]]]:
    """Por circuito, los tramos (desde, hasta, metros acumulados desde el tablero). Cada salida se une a la más cercana, y una
    sola baja al tablero, como se dibuja y se construye."""
    piso = {n.id: i for i, n in enumerate(p.niveles)}
    lugar = {d.id: (d.nivel_id, d.posicion) for d in p.dispositivos}
    salida = {}
    for c in p.circuitos:
        t = next((t for t in p.tableros if t.id == c.tablero_id), None)
        pendientes = [d.id for d in p.dispositivos if d.circuito_id == c.id and clase(d.tipo) in CON_CIRCUITO]
        if not t or not t.posicion or not pendientes:
            continue
        sitio = {**lugar, TABLERO: (t.nivel_id, t.posicion)}

        def lejos(a: str, b: str, sitio=sitio) -> float:
            return _recto(sitio[a][1], sitio[b][1]) + PLANTA * abs(piso[sitio[a][0]] - piso[sitio[b][0]])
        cerca, metros, tramos = {i: (lejos(TABLERO, i), TABLERO) for i in pendientes}, {TABLERO: 0.0}, []
        while cerca:
            i = min(cerca, key=lambda i: (cerca[i][0], i))
            d, desde = cerca.pop(i)
            metros[i] = metros[desde] + d
            tramos.append((desde, i, round(metros[i], 2)))
            for j in cerca:
                if cerca[j][1] == TABLERO or lejos(i, j) < cerca[j][0] - 1e-9:
                    cerca[j] = lejos(i, j), i
        salida[c.id] = tramos
    return salida


def _posiciones(circuitos: list[Circuito], apartadas: set[int]) -> list[Circuito]:
    """Espacios del tablero: impares a la izquierda, pares a la derecha, y las fases se alternan por fila."""
    ocupadas, lugar = set(apartadas), {}
    for c in sorted(circuitos, key=lambda c: c.volts != 240):
        for i in range(1, 1000):
            pedidas = [i, i + 2] if c.volts == 240 else [i]
            if not ocupadas & set(pedidas) and (c.volts == 240 or "AB"[(i - 1) // 2 % 2] == c.fases[0]):
                break
        ocupadas |= set(pedidas)
        lugar[c.id] = pedidas
    return [c.model_copy(update={"posiciones": lugar[c.id]}) for c in circuitos]


def _longitudes(p) -> None:
    alturas = {d.id: altura(d) for d in p.dispositivos}
    sube = CIELO - catalogo().tipos["tablero"].altura_m
    tramos = rutas(p)

    def medida(metros: float | None, falta: str) -> Dato:
        return Dato[Positivo](valor=metros and max(round(metros, 1), 0.1), estado="propuesto" if metros else "revisar",
                              origen="recorrido medido en el plano" if metros else falta)
    p.circuitos = [c.model_copy(update={"longitud_m": medida(
        max((sube + m + max(CIELO - alturas[i], 0) for _, i, m in tramos[c.id]), default=None) if c.id in tramos else None,
        "se conoce al ubicar los dispositivos")}) for c in p.circuitos]
    medidor, supuesta = next((d for d in p.dispositivos if d.tipo == "medidor"), None), cargar().valor("criterio-acometida", "longitud_m")

    piso = {n.id: i for i, n in enumerate(p.niveles)}
    por_id = {t.id: t for t in p.tableros}

    def alimentador(t: Tablero) -> float | None:
        if t.alimentado_por:
            de = por_id[t.alimentado_por]
            return _recto(t.posicion, de.posicion) + PLANTA * abs(piso[t.nivel_id] - piso[de.nivel_id]) + 2 * sube if t.posicion and de.posicion else None
        if t.id == unidades.PANEL or t.posicion and not medidor:
            return supuesta
        if not t.posicion:
            return None
        return _recto(t.posicion, medidor.posicion) + sube + CIELO - altura(medidor)

    def dato(t: Tablero) -> Dato:
        d = medida(alimentador(t), "falta ubicar el tablero principal")
        return d.model_copy(update={"origen": SUPUESTA}) if t.alimentado_por is None and d.valor and (t.id == unidades.PANEL or not medidor) else d
    p.tableros = [t.model_copy(update={"longitud_alimentador_m": dato(t)}) for t in p.tableros]


def necesita_gfci(p, d: Dispositivo, reglas: Reglas) -> bool:
    reg = reglas.por_id["falla-tierra"].parametros
    r = next((r for r in p.recintos if r.id == d.recinto_id), None)
    if r is None or r.exterior.valor or r.tipo.valor in reg["recintos"]:
        return True
    # En una planta abierta la cocina es parte de la sala o del comedor.
    if (r.tipo.valor == "cocina" or d.tipo == "toma-alta" and r.tipo.valor in reg["con_cocina"]) and reg["altura_encimera_m"] <= (d.altura_m.valor or 0) <= reg["altura_maxima_m"]:
        return True
    return any(m.recinto_id == r.id and m.tipo in reg["agua"] and math.dist(m.posicion, d.posicion) <= reg["cerca_del_agua_m"] for m in p.muebles)


def necesita_afci(p, c: Circuito, reglas: Reglas) -> bool:
    tipos = {r.id: r.tipo.valor for r in p.recintos}
    if unidades.de_circuito(c.id) == unidades.COMUN:  # la regla es para lo que está dentro de una vivienda
        return False
    return c.volts == 120 and any(d.circuito_id == c.id and tipos.get(d.recinto_id) in reglas.valor("falla-arco", "recintos") for d in p.dispositivos)


def asentar(campos: dict) -> dict:
    if not con_diseno(campos):
        return campos
    from electricos.diseno.revisar import revisar
    p = SimpleNamespace(**campos)
    de = {unidades.de_tablero(t.id) for t in p.tableros if t.id != unidades.PANEL} - {unidades.COMUN}
    if es_edificio(p):
        if p.tableros and de != set(unidades.apartamentos(p.recintos)):  # cambió cuántos apartamentos hay: esa instalación ya no sirve
            return _sin_diseno(campos)
        _colocar_edificio(p)
    elif de - {None}:
        return _sin_diseno(campos)
    else:
        _colocar(p)
    reglas = cargar()
    _longitudes(p)
    condiciones, _ = con_supuestos(p.requisitos.condiciones)
    p.resultados, validaciones = calcular(p.requisitos.servicio, condiciones, p.tableros, p.circuitos)
    for c in p.circuitos:
        necesita = necesita_afci(p, c, reglas)
        p.resultados.circuitos[c.id] = p.resultados.circuitos[c.id].model_copy(update={"falla_arco": reglas.resultado(necesita, ["falla-arco"])})
    p.resultados.dispositivos.update({d.id: ResultadosDispositivo(falla_tierra=reglas.resultado(necesita_gfci(p, d, reglas), ["falla-tierra"]))
                                      for d in p.dispositivos if clase(d.tipo) == "toma"})
    p.validaciones = [v for v in validaciones if v.regla_id not in ("falla-tierra", "falla-arco")] + _ubicacion(p, reglas, revisar(p))
    return vars(p)


def sin_ubicar(campos: dict) -> tuple[list[Tablero], list[Circuito]]:
    """Los tableros y circuitos de un edificio antes de proponer dónde va cada cosa."""
    p = SimpleNamespace(**campos)
    _colocar_edificio(p)
    return p.tableros, p.circuitos


def _sin_diseno(campos: dict) -> dict:
    return {**campos, "dispositivos": [], "tableros": [], "circuitos": [],
            "resultados": Resultados(tableros={}, circuitos={}), "validaciones": []}


def _colocar_edificio(p) -> None:
    """Resuelve cada apartamento aparte y los conecta al panel de medidores."""
    niveles = {n.id: [r for r in p.recintos if r.nivel_id == n.id] for n in p.niveles}
    p.dispositivos = [d.model_copy(update={"recinto_id": getattr(recinto_de(d.posicion, niveles[d.nivel_id]), "id", None)}) for d in p.dispositivos if d.nivel_id in niveles]
    medidor, tableros, circuitos, hechos = [d for d in p.dispositivos if d.tipo == "medidor"], [], [], {}
    for u in (*unidades.apartamentos(p.recintos), unidades.COMUN):
        s = recortar(p, u)
        _colocar(s)
        t, c, ds = devolver(s)
        if c or u != unidades.COMUN:  # sin nada en común no hace falta ese tablero
            tableros += t
            circuitos += c
        hechos |= {d.id: d for d in ds}
    antes = {d.id for d in p.dispositivos}
    p.tableros, p.circuitos = [panel(p), *tableros], circuitos
    p.dispositivos = [hechos[d.id] if d.id in hechos else d for d in p.dispositivos if d.id in hechos or d in medidor] + [d for i, d in hechos.items() if i not in antes]


def _colocar(p) -> None:
    """Los circuitos, el tablero de cada uno y sus espacios, en una vivienda."""
    from electricos.diseno.propuesta import salidas_nuevas
    niveles = {n.id for n in p.niveles}
    p.tableros = [t if t.nivel_id in niveles else t.model_copy(update={"nivel_id": p.niveles[0].id, "posicion": None}) for t in p.tableros]
    habia = bool(p.circuitos)
    p.tableros, p.circuitos, nuevos = circuitos_de(vars(p))
    ids = {c.id for c in p.circuitos}

    def ubicar(d: Dispositivo) -> Dispositivo:
        r = recinto_de(d.posicion, [r for r in p.recintos if r.nivel_id == d.nivel_id])
        return d.model_copy(update={"recinto_id": r and r.id, "circuito_id": d.circuito_id if d.circuito_id in ids else None})
    p.dispositivos = [ubicar(d) for d in p.dispositivos if d.nivel_id in niveles]
    if habia and nuevos:
        p.dispositivos += salidas_nuevas(vars(p), nuevos)
    # Una salida de un equipo que ya no está no tiene a qué servir.
    p.dispositivos = [d for d in p.dispositivos if d.circuito_id or d.procedencia.metodo not in ("equipo", "detectores-humo")]
    luces = {d.id: d.circuito_id for d in p.dispositivos if clase(d.tipo) == "luz"}
    p.dispositivos = [d.model_copy(update={"controla": [i for i in d.controla if i in luces],
                                           "circuito_id": next((luces[i] for i in d.controla if luces.get(i)), None)})
                      if clase(d.tipo) == "apagador" else d for d in p.dispositivos]
    p.circuitos = _repartir(p)
    puestos = {c.id: c for t in p.tableros
               for c in _posiciones([c for c in p.circuitos if c.tablero_id == t.id], {i for v in espacios(p, t).values() for i in v})}
    p.circuitos = [puestos[c.id] for c in p.circuitos]


def _ubicacion(p, reglas: Reglas, hallazgos: list[dict]) -> list:
    if not p.tableros:
        return []
    t, r = p.tableros[0].id, p.resultados
    gfci = sum(bool(x.falla_tierra and x.falla_tierra.valor) for x in r.dispositivos.values())
    afci = sum(bool(x.falla_arco and x.falla_arco.valor) for x in r.circuitos.values())
    lista = [reglas.validar("falla-tierra", t, None, f"{gfci} tomacorrientes la necesitan por su lugar"),
             reglas.validar("falla-arco", t, None, f"{afci} circuitos la necesitan por los cuartos que alimentan")]
    for id_ in ("tomas-paredes", "tomas-encimera", "tomas-lugares", "iluminacion-minima", "telecomunicaciones", "ubicacion-tablero",
                *(["circuitos-comunes"] if es_edificio(p) else []), *(["detectores-humo"] if es_apartamento(p) else [])):
        malos = [h for h in hallazgos if h["regla"] == id_]
        lista += [reglas.validar(id_, h["objetos"][0] if h["objetos"] else t, h["cumple"], h["texto"]) for h in malos]
        if not malos:
            lista.append(reglas.validar(id_, t, True, BIEN[0]))
    return lista
