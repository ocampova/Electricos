"""Los cuadros que pide el reglamento del CFIA, como filas de texto. El DXF, la web y las pruebas usan los mismos."""
import math
import statistics
from dataclasses import dataclass

from electricos import unidades
from electricos.calc.motor import APARTE, PLACA, SIN_CARGA, SIN_NEUTRO, Motor
from electricos.calc.base import con_supuestos
from electricos.calc.reglas import NORMA, cargar
from electricos.diseno.asentar import SUPUESTA, espacios
from electricos.diseno.catalogo import catalogo
from electricos.diseno.edificio import de_dispositivo, es_edificio

REVISAR = "REVISAR"
PREVISTA = "PREVISTA"
MM = {'1/2"': 13, '3/4"': 19, '1"': 25, '1 1/4"': 32, '1 1/2"': 38, '2"': 51, '2 1/2"': 63, '3"': 76}


def numero(v, digitos: int = 0) -> str:
    return REVISAR if v is None else f"{v:,.{digitos}f}".replace(",", " ").replace(".", ",")


def calibre(v) -> str:
    return REVISAR if v is None else "SIN NEUTRO" if v == SIN_NEUTRO else f"{v} {'kcmil' if '/' not in v and int(v) >= 250 else 'AWG'}"


def _v(r):
    return r.valor if r else None


def acometida(condiciones) -> str:
    """Material y aislamiento del alimentador; vacíos son los mismos de los circuitos."""
    c = condiciones
    return f"{c.material_acometida.valor or c.material_conductor.valor or REVISAR} {c.aislamiento_acometida.valor or c.aislamiento.valor or REVISAR}".upper()


def tubo(r, condiciones) -> str:
    return f"{r.tubo.valor} {condiciones.canalizacion.valor}" if _v(r.tubo) else REVISAR


def en_mm(s: str) -> str:
    """1/2" PVC es 13 PVC: en los cuadros el tubo va en milímetros."""
    t = next((t for t in sorted(MM, key=len, reverse=True) if s.startswith(f"{t} ")), None)
    return f"{MM[t]}{s[len(t):]}" if t else s


def con_gfci(p) -> set[str]:
    """Los circuitos con falla a tierra: por el lugar de sus tomacorrientes o, en 240 V, por costumbre."""
    return {d.circuito_id for d in p.dispositivos if (r := p.resultados.dispositivos.get(d.id)) and _v(r.falla_tierra)} | {c.id for c in p.circuitos if c.volts == 240}


def especial(p, c, gfci: set[str]) -> str:
    return "-".join([*(["AFCI"] if _v(p.resultados.circuitos[c.id].falla_arco) else []), *(["GFCI"] if c.id in gfci else [])])


@dataclass(frozen=True)
class Panel:
    """Los espacios de un tablero. `total` es None si no cabe en los tamaños de la regla."""
    total: int | None
    usados: int
    libres: list[int]
    supresor: list[int]
    barras_a: int | None


def panel(p, t) -> Panel:
    c = cargar().por_id["criterio-espacios"].parametros
    ocupados = {i for lugar in espacios(p, t).values() for i in lugar} | {i for x in p.circuitos if x.tablero_id == t.id for i in x.posiciones}
    supresor = []
    if _v(p.resultados.tableros[t.id].supresor_sobretensiones):
        i = next(i for i in range(1, 200) if not {i, i + 2} & ocupados)
        supresor = [i, i + 2]
        ocupados |= {*supresor}
    casa = t.alimentado_por is None and t.id != unidades.PANEL and p.requisitos.tipo_vivienda == "casa"
    total = next((n for n in c["espacios"] if n >= (c["casa_min"] if casa else 0) and n >= max(ocupados, default=0) and n - len(ocupados) >= math.ceil(n * c["libre"])), None)
    a = _v(p.resultados.tableros[t.id].interruptor_a)
    return Panel(total, len(ocupados), [i for i in range(1, (total or 0) + 1) if i not in ocupados], supresor, next((b for b in c["barras_a"] if a and b >= a), None))


def _seguidos(lista: list[int]) -> str:
    """12, 14 a 24"""
    tramos: list[list[int]] = []
    for i in lista:
        if tramos and tramos[-1][-1] == i - 1:
            tramos[-1].append(i)
        else:
            tramos.append([i])
    return ", ".join(str(x[0]) if len(x) == 1 else f"{x[0]}{',' if len(x) == 2 else ' A'} {x[-1]}" for x in tramos)


def sin_circuito(p, condiciones, t) -> list[list[str]]:
    """Las filas del cuadro que no son circuitos: el supresor y los espacios libres."""
    q, s, filas = panel(p, t), cargar().valor("criterio-espacios", "supresor"), []
    if q.supresor:
        filas.append(["-".join(map(str, q.supresor)), "SPD", f"SUPRESOR DE SOBRETENSIONES TIPO {s['tipo']}, {s['ka']} kA", "-", "-", "240", "2", numero(s["interruptor_a"]), *[calibre(s["calibre"])] * 3,
                      condiciones.aislamiento.valor or REVISAR, en_mm(f"{s['tubo']} {condiciones.canalizacion.valor}"), "-", "-", "-"])
    if q.libres:
        filas.append(["-", "-", f"LIBRES: {_seguidos(q.libres)}", *["-"] * (len(CIRCUITOS) - 3)])
    return filas


CIRCUITOS = ["CIRC.", "ID", "DESCRIPCIÓN", "VA FASE A", "VA FASE B", "V", "POLOS", "PROT. (A)", "FASES", "NEUTRO", "TIERRA", "AISLAMIENTO",
             "TUBO (mm)", "L (m)", "CAÍDA %", "PROTECCIÓN"]


def de_circuitos(p, condiciones, t=None) -> list[list[str]]:
    """Las filas de un tablero: primero lo que alimenta a otros tableros. Sin `t`, el principal."""
    t = t or p.tableros[0]
    gfci = con_gfci(p)
    filas, fp = [], condiciones.factor_potencia.valor
    for id_, lugar in espacios(p, t).items():
        r, h = p.resultados.tableros[id_], next(x for x in p.tableros if x.id == id_)
        demanda = _v(r.demanda_w)
        filas.append(["-".join(map(str, lugar)), unidades.rotulo(id_), f"TABLERO {unidades.rotulo(id_)}", *[numero(demanda and fp and demanda / fp / 2)] * 2, "240", "2", numero(_v(r.interruptor_a)),
                      calibre(_v(r.calibre_fase)), calibre(_v(r.calibre_neutro)), calibre(_v(r.calibre_tierra)),
                      (condiciones.aislamiento_acometida.valor or condiciones.aislamiento.valor or REVISAR), en_mm(tubo(r, condiciones)),
                      numero(h.longitud_alimentador_m.valor, 1), numero(_v(r.caida_pct), 2), "-"])
    for c in sorted((c for c in p.circuitos if c.tablero_id == t.id), key=lambda c: c.posiciones):
        r = p.resultados.circuitos[c.id]
        va = c.carga_w.valor and condiciones.factor_potencia.valor and c.carga_w.valor / condiciones.factor_potencia.valor
        sin = "SIN CÁLCULO" if c.uso == "bano" else PREVISTA if c.uso == "prevista" else None
        carga = sin if sin and not va else numero(va and va / len(c.fases))
        filas.append([
            "-".join(map(str, c.posiciones)), c.id, c.descripcion.upper(), *(carga if f in c.fases else "" for f in "AB"), str(c.volts),
            str(len(c.fases)), numero(_v(r.interruptor_a)), calibre(_v(r.calibre_fase)), calibre(_v(r.calibre_neutro)), calibre(_v(r.calibre_tierra)),
            condiciones.aislamiento.valor or REVISAR, en_mm(tubo(r, condiciones)),
            numero(c.longitud_m.valor, 1), "-" if sin and not va else numero(_v(r.caida_pct), 2), especial(p, c, gfci) or "-"])
    return filas


# --- Edificios: los tableros iguales van en un solo cuadro ---

LARGO, CAIDA = CIRCUITOS.index("L (m)"), CIRCUITOS.index("CAÍDA %")
CASI_M = 1.5  # m: diferencia de longitud entre dos circuitos que igual son el mismo
PROPIO = ("ALIMENTACIÓN", "LONGITUD", "PROTECCIÓN")  # del cable que llega a cada uno: van en la tabla de medidores


def corto(id_: str) -> str:
    """CA1 y CB1 son el C1 de dos apartamentos iguales."""
    u = unidades.de_circuito(id_) or unidades.de_tablero(id_)
    return unidades.adentro(id_, u) if u else id_


def _iguales(p, condiciones, a, b) -> bool:
    if unidades.COMUN in (unidades.de_tablero(a.id), unidades.de_tablero(b.id)) or corto(a.id) != corto(b.id):
        return False

    def firma(t) -> list:
        filas = [[x for k, x in enumerate(f) if k not in (1, LARGO, CAIDA)] for f in de_circuitos(p, condiciones, t) if not f[1].startswith("T")]
        return [filas, sin_circuito(p, condiciones, t), [f for f in del_tablero(p, condiciones, t) if f[0] not in PROPIO]]
    largos = [[c.longitud_m.valor or 0 for c in sorted((c for c in p.circuitos if c.tablero_id == t.id), key=lambda c: c.posiciones)] for t in (a, b)]
    return firma(a) == firma(b) and all(abs(x - y) <= CASI_M for x, y in zip(*largos, strict=True))


def grupos(p, condiciones) -> list[list]:
    """Los tableros, juntos los que son iguales. En una casa, cada uno aparte. El panel de medidores tiene su propia tabla."""
    lista: list[list] = []
    for t in p.tableros:
        if t.id == unidades.PANEL:
            continue
        g = next((g for g in lista if _iguales(p, condiciones, g[0], t)), None) if es_edificio(p) else None
        if g is None:
            lista.append([t])
        else:
            g.append(t)
    return lista


def nombres(ids: list[str]) -> str:
    ids = [unidades.rotulo(i) for i in ids]
    return ids[0] if len(ids) == 1 else f"{', '.join(ids[:-1])} Y {ids[-1]}"


def del_grupo(p, condiciones, g: list) -> list[list[str]]:
    """Los circuitos de unos tableros iguales, con el nombre que tienen en común y la mayor longitud y caída."""
    if len(g) == 1:
        return de_circuitos(p, condiciones, g[0])
    todas = [de_circuitos(p, condiciones, t) for t in g]

    def mayor(valores: list[str]) -> str:
        return REVISAR if REVISAR in valores else max(valores, key=lambda v: float(v.replace(" ", "").replace(",", ".")) if v != "-" else -1)
    return [[corto(x) if k == 1 else mayor([t[i][k] for t in todas]) if k in (LARGO, CAIDA) else x for k, x in enumerate(f)] for i, f in enumerate(todas[0])]


def datos_del_grupo(p, condiciones, g: list) -> list[tuple[str, str]]:
    filas = del_tablero(p, condiciones, g[0])
    return filas if len(g) == 1 else [(k, "VER LA TABLA DE MEDIDORES" if k in PROPIO else v) for k, v in filas]


MEDIDORES = ["TABLERO", "SIRVE A", "PROT. (A)", "CONECTADA VA", "DEMANDA VA", "FASES", "NEUTRO", "TIERRA", "AISLAMIENTO", "TUBO", "L (m)", "CAÍDA %", "BARRA A EN FASE"]


def medidores(p, condiciones) -> list[list[str]]:
    """Un medidor, una protección y un cable por cada apartamento, y otro para lo que es de todos."""
    fp, filas = condiciones.factor_potencia.valor, []
    cargas = {t.id: [c.carga_w.valor for c in p.circuitos if unidades.de_circuito(c.id) == unidades.de_tablero(t.id) and c.uso not in SIN_CARGA] for t in p.tableros}
    m = Motor(p.requisitos.servicio, condiciones)
    completa = all(c.carga_w.valor for c in p.circuitos if c.uso not in SIN_CARGA)
    cruce = m.cruces(p.circuitos, m.demanda(p.circuitos)[0])[0] if completa else {}
    for t in (t for t in p.tableros if t.alimentado_por == unidades.PANEL):
        r, u = p.resultados.tableros[t.id], unidades.de_tablero(t.id)
        total, demanda = sum(cargas[t.id]) if None not in cargas[t.id] else None, _v(r.demanda_w)
        filas.append([t.id, unidades.nombre(u).upper(), f"2P-{numero(_v(r.interruptor_a))}" if _v(r.interruptor_a) else REVISAR, numero(total and fp and total / fp), numero(demanda and fp and demanda / fp),
                      calibre(_v(r.calibre_fase)), calibre(_v(r.calibre_neutro)), calibre(_v(r.calibre_tierra)), acometida(condiciones), tubo(r, condiciones),
                      numero(t.longitud_alimentador_m.valor, 1), numero(_v(r.caida_pct), 2), cruce.get(u, REVISAR)[0] if u in cruce else REVISAR])
    return filas


def resumen(p, condiciones) -> list[tuple[str, str]]:
    """Tabla B del reglamento: vivienda sin transformador propio."""
    t = p.tableros[0]
    r, fp = p.resultados.tableros[t.id], condiciones.factor_potencia.valor
    cargas = [c.carga_w.valor for c in p.circuitos if c.uso not in APARTE]
    total = sum(cargas) if cargas and None not in cargas else None
    demanda, caida = _v(r.demanda_w), _v(r.caida_pct)
    return [("kVA TOTALES", numero(total and fp and total / fp / 1000, 2)), ("kVA DEMANDADOS", numero(demanda and fp and demanda / fp / 1000, 2)),
            ("FACTOR DE DEMANDA", numero(demanda / total if demanda and total else None, 2)), ("FACTOR DE POTENCIA", numero(fp, 2)),
            ("ACOMETIDA", "MONOFÁSICA, 3 HILOS"), ("INTERRUPTOR PRINCIPAL", f"2P-{numero(_v(r.interruptor_a))} A" if _v(r.interruptor_a) else REVISAR),
            ("CONDUCTORES", acometida(condiciones)), ("CALIBRE FASES", calibre(_v(r.calibre_fase))), ("CALIBRE NEUTRO", calibre(_v(r.calibre_neutro))), ("CALIBRE TIERRA", calibre(_v(r.calibre_tierra))),
            ("LONGITUD (m)", numero(t.longitud_alimentador_m.valor, 1)), ("VOLTAJE NOMINAL", "120/240 V"),
            ("VOLTAJE CALCULADO", REVISAR if caida is None else f"{numero(240 * (1 - caida / 100), 1)} V"),
            ("CAÍDA DE TENSIÓN", REVISAR if caida is None else f"{numero(240 * caida / 100, 2)} V ({numero(caida, 2)} %)")]


def del_tablero(p, condiciones, t=None) -> list[tuple[str, str]]:
    """Datos del tablero que van con el cuadro de circuitos."""
    t = t or p.tableros[0]
    fp, suyos = condiciones.factor_potencia.valor, {t.id, *espacios(p, t)}
    por_fase = {f: [c.carga_w.valor and c.carga_w.valor / len(c.fases) for c in p.circuitos if c.tablero_id in suyos and f in c.fases and c.uso not in APARTE] for f in "AB"}
    r = p.resultados.tableros[t.id]

    def amperios(f: str) -> str:
        return numero(sum(por_fase[f]) / fp / 120 if fp and None not in por_fase[f] else None, 1)
    q, icc, a = panel(p, t), _v(r.capacidad_interruptiva_a), _v(r.interruptor_a)
    cargas = [c.carga_w.valor for c in p.circuitos if c.tablero_id in suyos and c.uso not in APARTE]
    total, demanda = sum(cargas) if cargas and None not in cargas else None, _v(r.demanda_w)
    metros, servicio = t.longitud_alimentador_m.valor, t.alimentado_por is None
    aprox = total and fp and total / fp * cargar().valor("criterio-demanda", "factor")
    return [("TIPO", f"{cargar().valor('criterio-espacios', 'marca')}, PARA EMPOTRAR, 120/240 V, 1 FASE, 3 HILOS, CON BARRAS DE NEUTRO Y TIERRA"),
            ("ESPACIOS", f"{q.total}: {q.usados} USADOS Y {len(q.libres)} LIBRES" if q.total else REVISAR), ("BARRAS", f"{q.barras_a} A" if q.barras_a else REVISAR),
            ("PROTECCIÓN", (f"2P-{a} A" if a else REVISAR) + (", EN EL PANEL DE MEDIDORES" if t.alimentado_por == unidades.PANEL else f", EN EL TABLERO {unidades.rotulo(t.alimentado_por)}" if t.alimentado_por else ", PRINCIPAL, EN EL PEDESTAL DEL MEDIDOR. OTRO IGUAL EN EL TABLERO")),
            ("ALIMENTACIÓN", alimentacion(r, condiciones, t.alimentado_por is None)), ("LONGITUD", f"{numero(metros, 1)} m" if metros else REVISAR),
            ("CARGA CONECTADA / DEMANDADA", f"{numero(total and fp and total / fp)} / {numero(demanda and fp and demanda / fp)} VA"),
            ("FACTOR DE DEMANDA / DE POTENCIA", f"{numero(demanda / total if demanda and total else None, 2)} / {numero(fp, 2)}"),
            *([(f"DEMANDA AL {numero(cargar().valor('criterio-demanda', 'factor') * 100)} %, PARA COMPARAR", f"{numero(aprox)} VA, {numero(aprox and aprox / 240, 1)} A. NO SE USA PARA ESCOGER EL EQUIPO")] if servicio else []),
            ("CORRIENTE CONECTADA FASE A / B", f"{amperios('A')} / {amperios('B')} A"), ("CORRIENTE DEMANDADA", f"{numero(_v(r.corriente_a), 1)} A"),
            ("CORTOCIRCUITO DISPONIBLE", cortocircuito(p, icc))]


def cortocircuito(p, icc) -> str:
    """Si la compañía no lo ha dado, se dice que es un supuesto."""
    return f"{numero(icc)}{' A' if icc else ''}{'' if p.requisitos.servicio.corriente_cortocircuito_a.valor or not icc else ' (SUPUESTO)'}"


def alimentacion(r, condiciones, principal: bool) -> str:
    """Los conductores que llegan a un tablero y su tubo. La tierra al electrodo va aparte."""
    neutro, tierra = calibre(_v(r.calibre_neutro)), _v(r.calibre_tierra_equipos) if principal else _v(r.calibre_tierra)
    return (f"2 FASES {calibre(_v(r.calibre_fase))}, {neutro if neutro == 'SIN NEUTRO' else 'NEUTRO ' + neutro}{'' if principal and not tierra else ', TIERRA ' + calibre(tierra)}, "
            f"{acometida(condiciones)}, TUBO {tubo(r, condiciones)}")


def alturas(p) -> dict[str, float | None]:
    """La altura más usada de cada tipo en este plano; el equipo de trabajo puede tener las suyas."""
    vistas = {}
    for d in p.dispositivos:
        if d.altura_m.valor is not None:
            vistas.setdefault(d.tipo, []).append(d.altura_m.valor)
    return {k: t.altura_m if k not in vistas or t.altura_m in (m := statistics.multimode(vistas[k])) else m[0] for k, t in catalogo().tipos.items()}


def llegada(c) -> str:
    """Lo que dice la flecha de un circuito: "TA/ 10-12"."""
    return f"{unidades.rotulo(c.tablero_id)}/ {'-'.join(map(str, c.posiciones))}"


def sigla(p, d) -> str:
    """CAL, SEC, COC: el equipo que alimenta una salida especial."""
    if d.tipo in ("evaporadora", "condensadora"):  # su letra ya lo dice
        return ""
    c = d.circuito_id and catalogo().tipos[d.tipo].volts != 120 and next((c for c in p.circuitos if c.id == d.circuito_id), None)
    return c.descripcion.upper()[:3].strip() if c else ""


TRAZOS = {"tuberia": "TUBERÍA POR CIELO, PARED O PISO, CON EL NÚMERO DE CONDUCTORES INDICADO", "llegada": "LLEGADA AL TABLERO: TABLERO/ CIRCUITO",
          "letra": "LUZ Y LA LETRA DEL APAGADOR QUE LA ENCIENDE"}
SIMBOLOGIA = ["", "DESCRIPCIÓN", "VOLTIOS", "POTENCIA", "AMPERIOS", "S.N.P.T."]


def simbologia(p) -> list[list[str]]:
    """Tipo, descripción, tensión, potencia, amperios y altura de lo que se usó. Una salida con su propio circuito va en su fila.
    Las alturas distintas a la habitual se rotulan en el plano."""
    a, altura, circuitos = cargar().por_id["criterio-aparatos"].parametros, alturas(p), {c.id: c for c in p.circuitos}
    filas, juntos = [], {}
    if edificio := es_edificio(p):  # de los apartamentos iguales basta uno
        juntos = {g[0].id: [t.id for t in g] for g in grupos(p, con_supuestos(p.requisitos.condiciones)[0])}
        quedan = {unidades.de_tablero(i) for i in juntos}
        de = de_dispositivo(p)

    def fila(tipo: str, nombre: str = "", volts="-", potencia: str = "-", amperios: str = "-") -> None:
        t = catalogo().tipos[tipo]
        filas.append([tipo, t.nombre.upper() + nombre, str(volts), potencia, amperios,
                      "EN EL CIELO" if not t.muro else "SEGÚN EQUIPO" if altura[tipo] is None else f"{numero(altura[tipo], 2)} m"])
    for tipo, t in catalogo().tipos.items():
        suyos = [d for d in p.dispositivos if d.tipo == tipo and (not edificio or tipo == "medidor" or de[d.id] in quedan)]
        if tipo == "tablero":
            for x in (t for t in p.tableros if not edificio or t.id in juntos):
                barras = panel(p, x).barras_a
                fila(tipo, "", "120/240", amperios=f"{barras} A" if barras else REVISAR)
                filas[-1][1] = (f"TABLERO{'S' if len(juntos[x.id]) > 1 else ''} {nombres(juntos[x.id])}" if edificio else f"TABLERO {unidades.rotulo(x.id)}{', PRINCIPAL' if x.alimentado_por is None else ''}")
        elif not suyos:
            continue
        elif w := a["luces_w"].get(tipo):
            fila(tipo, "" if tipo == "extractor" else " LED", t.volts, f"{w} W", f"{numero(w / t.volts, 2)} A")
        elif x := a["amperios"].get(tipo):
            fila(tipo, " CON POLO A TIERRA, A PRUEBA DE MANIPULACIÓN (TR)" if t.clase == "toma" else "", t.volts, amperios=f"{x} A")
        elif t.clase in ("toma", "equipo"):
            for id_ in dict.fromkeys(d.circuito_id for d in suyos):
                if (c := circuitos.get(id_)) is None:
                    fila(tipo, "", t.volts or REVISAR, REVISAR, REVISAR)
                    continue
                i = _v(p.resultados.circuitos[c.id].interruptor_a)
                if t.clase == "toma":
                    i = next((x for x in a["toma_240_a"] if i and x >= i), None)
                w = c.carga_w.valor
                tipico = edificio and any(len(g) > 1 for i, g in juntos.items() if unidades.de_tablero(i) == unidades.de_circuito(c.id))
                fila(tipo, f"{f', {s}' if (s := sigla(p, next(d for d in suyos if d.circuito_id == c.id))) else ''}: {c.descripcion.upper()}, {corto(c.id) if tipico else c.id}", c.volts, PREVISTA if c.uso == "prevista" else "INCLUIDA" if c.uso in SIN_CARGA else f"{numero(w)} W" if w else REVISAR, f"{numero(i)} A" if i else REVISAR)
        elif t.clase == "detector":
            fila(tipo, "", t.volts, "SEGÚN MARCA", "SEGÚN MARCA")
        else:
            fila(tipo)
            if tipo == "medidor" and edificio:
                filas[-1][1] = f"{unidades.PANEL}, PANEL DE {sum(t.alimentado_por == unidades.PANEL for t in p.tableros)} MEDIDORES"
    return filas


def falta_algo(p) -> bool:
    """Si algún resultado del cuadro quedó sin valor."""
    sin_carga = {c.id for c in p.circuitos if c.uso in SIN_CARGA}
    return any(x and x.valor is None for id_, r in (*p.resultados.tableros.items(), *p.resultados.circuitos.items()) if id_ not in sin_carga for _, x in r)


def notas(p, condiciones, supuestos: list[str]) -> list[str]:
    llamados = {"material_conductor": "MATERIAL", "aislamiento": "AISLAMIENTO", "temperatura_ambiente_c": "TEMPERATURA", "canalizacion": "TUBO",
               "caida_maxima_pct": "CAÍDA MÁXIMA", "factor_potencia": "FACTOR DE POTENCIA"}
    lista = [f"SEGÚN EL CÓDIGO ELÉCTRICO DE COSTA RICA ({NORMA.edicion.upper()}) Y EL REGLAMENTO DEL CFIA.",
             "TODAS LAS REGLAS DE CÁLCULO ESTÁN EN BORRADOR HASTA QUE UN INGENIERO LAS APRUEBE.",
             *([f"{REVISAR}: FALTA UN DATO O EL PROGRAMA NO PUEDE DECIDIRLO."] if falta_algo(p) else []),
             f"CIRCUITOS CON CONDUCTORES DE {(condiciones.material_conductor.valor or REVISAR).upper()}. LAS LONGITUDES SE MIDIERON EN EL PLANO.",
             "GFCI: PROTECCIÓN DE FALLA A TIERRA. AFCI: PROTECCIÓN DE FALLA POR ARCO.",
             "LAS RAYAS SOBRE CADA TRAMO DE TUBERÍA SON SUS CONDUCTORES: FASES, NEUTRO, RETORNOS Y VIAJEROS DE LOS APAGADORES Y, CON SU SÍMBOLO EN LA PUNTA, LA TIERRA.",
             "LA FLECHA DE CADA CIRCUITO DICE SU TABLERO Y LOS ESPACIOS QUE OCUPA. EL APAGADOR LLEVA LA LETRA DE SUS LUCES; CON UN 3 DELANTE ES DE TRES VÍAS.",
             "A CADA CAJA DE APAGADOR BAJA UN NEUTRO DE PREVISIÓN, PARA APAGADORES INTELIGENTES. SUS LETRAS DICEN CUÁNTAS TECLAS LLEVA.",
             "COLORES: FASES ROJO O AZUL; RETORNOS NEGRO; NEUTRO BLANCO; TIERRA VERDE. EN TODA CAJA SE DEJAN AL MENOS 15 cm DE CABLE.",
             "S.N.P.T.: ALTURA SOBRE EL NIVEL DE PISO TERMINADO, AL CENTRO DE LA CAJA."]
    lista.append("SIMBOLOGÍA: LOS AMPERIOS DE UN TOMACORRIENTE O APAGADOR SON SU CAPACIDAD; LOS DE UN EQUIPO FIJO, SU PROTECCIÓN. "
                 "LA CARGA DE LOS CIRCUITOS DE LUCES SALE DEL ÁREA, NO DE SUMAR LUMINARIAS.")
    if (t := p.tableros[0]).longitud_alimentador_m.origen == SUPUESTA:
        lista.append(f"LA CAÍDA DE TENSIÓN DE LA ACOMETIDA SE CALCULÓ A UNA DISTANCIA DE {numero(t.longitud_alimentador_m.valor)} m. SI LA REAL ES DISTINTA, SE DEBE RECALCULAR LA CAÍDA Y EL CABLE.")
    if any(c.uso == "prevista" for c in p.circuitos):
        lista.append("LAS PREVISTAS QUEDAN CON SU TUBO, SU CABLE Y SU PROTECCIÓN, Y NO SUMAN CARGA. ANTES DE CONECTAR EL EQUIPO HAY QUE RECALCULAR CON SU PLACA.")
    if any(c.uso in PLACA for c in p.circuitos):
        lista.append("AIRES ACONDICIONADOS Y MOTORES: SI LA PLACA DEL EQUIPO PIDE OTRA PROTECCIÓN, MANDA LA PLACA.")
    if es_edificio(p):
        lista += ["CADA APARTAMENTO Y LOS SERVICIOS COMUNES TIENEN SU MEDIDOR Y SU PROTECCIÓN EN EL PANEL DE MEDIDORES.",
                  "EN EL PLANO, TA/ 3 ES EL CIRCUITO DEL ESPACIO 3 DEL TABLERO TA. LOS TABLEROS IGUALES VAN EN UN SOLO CUADRO, CON LA MAYOR LONGITUD.",
                  "LA COMPAÑÍA ELÉCTRICA DEFINE EL PUNTO DE ENTREGA Y SI HACE FALTA UN TRANSFORMADOR."]
    if supuestos:
        lista.append(f"SUPUESTO POR FALTA DE DATOS: {', '.join(llamados[k] for k in supuestos)}.")
    return lista


def notas_de_obra(p) -> list[str]:
    """Lo que la oficina pide en todos sus planos a quien instala."""
    calibre_tgp, m = "3x14 AWG", cargar().por_id["criterio-acometida"].parametros["propiedad_m"]
    return ["EL PLANO ELÉCTRICO SE RESPETA COMPLETO: INTERRUPTOR PRINCIPAL, CABLES DE LA ACOMETIDA, TABLERO, TUBERÍAS Y CIRCUITOS. CUALQUIER CAMBIO SE CONSULTA ANTES CON EL INGENIERO DISEÑADOR; SI NO, QUEDA BAJO RESPONSABILIDAD DEL PROPIETARIO.",
            "EL PLANO INDICA EL ARREGLO GENERAL. LA UBICACIÓN EXACTA, LAS DISTANCIAS Y LAS ALTURAS SE AJUSTAN A LAS CONDICIONES REALES DE LA OBRA. LO QUE NO ESTÉ DIBUJADO PERO HAGA FALTA PARA QUE EL SISTEMA FUNCIONE QUEDA INCLUIDO.",
            "LAS CAJAS OCTOGONALES Y RECTANGULARES SON METÁLICAS, DE USO PESADO, CON SELLO UL, CON SUS CONECTORES Y SU TAPA. SIN EXCEPCIONES.",
            "LOS APAGADORES VAN EN CAJA CUADRADA DE 4x4 PULGADAS, DE DOBLE FONDO, CON ARO DE REPELLO.",
            "LA TIERRA LLEGA A TODOS LOS CIRCUITOS DE LUCES Y A CADA CAJA DE APAGADOR. TODA CAJA O PARTE METÁLICA SE ATERRIZA.",
            "LOS EMPALMES SE HACEN SOLO DENTRO DE CAJAS, CON CONECTORES DE TORSIÓN CON SELLO UL.",
            "LA TUBERÍA ES PVC TIPO A CON SELLO UL, PEGADA CON SU PEGAMENTO. DONDE QUEDE EXPUESTA ES METÁLICA (EMT).",
            "LA TUBERÍA DEL CIELO VA SUJETA A LA ESTRUCTURA DEL TECHO CON GAZAS GALVANIZADAS.",
            "LA TUBERÍA DE LOS APAGADORES ES DE 19 mm HASTA LA CAJA.",
            f"NO SE PERMITE CABLE TSJ. PARA BAJAR A LAS LÁMPARAS SE USA CABLE TGP {calibre_tgp} (TC-ER) O CABLE THHN EN TUBO BIEX METÁLICO DE 13 mm, CON SUS CONECTORES.",
            "EN EL TABLERO, LOS NEUTROS Y LAS TIERRAS VAN EN BARRAS SEPARADAS, EN EL ORDEN DE SUS CIRCUITOS. EL NEUTRO SE UNE CON LA TIERRA SOLO EN EL INTERRUPTOR PRINCIPAL.",
            "SE IDENTIFICAN TODOS LOS CIRCUITOS EN EL TABLERO Y SE DEJAN 2 TUBOS DE 19 mm DE PREVISTA HASTA EL CIELO.",
            f"EL MEDIDOR Y EL INTERRUPTOR PRINCIPAL VAN EN UN PEDESTAL DE CONCRETO A NO MÁS DE {m} m DE LA LÍNEA DE PROPIEDAD, FRENTE A LA CALLE, FÁCILES DE LEER Y PROTEGIDOS DE LA LLUVIA. SE DEJAN COLAS DE CABLE DE 30 cm.",
            "LAS REDES ELÉCTRICA Y DE TELECOMUNICACIONES VAN SEPARADAS AL MENOS 15 cm, Y 30 cm EN LA ACOMETIDA.",
            "LA RED DE DATOS Y TELÉFONO ES UTP CATEGORÍA 6. EL INTERCOMUNICADOR, SI SE PONE, SE ALIMENTA DEL CIRCUITO DE TOMACORRIENTES MÁS CERCANO CON UN FUSIBLE DE 5 A, EN TUBO DE 13 mm.",
            "LA CONDENSADORA DEL AIRE ACONDICIONADO VA EN PEDESTAL, CON SU DESCONECTADOR NEMA 3R A LA VISTA Y A NO MÁS DE 1 m.",
            "EL INGENIERO HACE INSPECCIONES SI SE ACUERDAN POR ESCRITO CON EL PROPIETARIO. SIN ESE ACUERDO NO RESPONDE POR LA INSTALACIÓN."]
