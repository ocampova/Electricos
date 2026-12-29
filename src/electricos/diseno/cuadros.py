"""Los cuadros que pide el reglamento del CFIA, como filas de texto. El DXF, la web y las pruebas usan los mismos."""
import statistics

from electricos.calc.motor import SIN_NEUTRO
from electricos.calc.reglas import NORMA
from electricos.diseno.asentar import espacios
from electricos.diseno.catalogo import catalogo

REVISAR = "REVISAR"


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


CIRCUITOS = ["ESP.", "CIRC.", "DESCRIPCIÓN", "VA", "V", "FASE", "POLOS", "PROT. (A)", "FASES", "NEUTRO", "TIERRA", "AISLAMIENTO",
             "TUBO", "L (m)", "CAÍDA %", "PROTECCIÓN"]


def de_circuitos(p, condiciones, t=None) -> list[list[str]]:
    """Las filas de un tablero: primero lo que alimenta a otros tableros. Sin `t`, el principal."""
    t = t or p.tableros[0]
    gfci = {d.circuito_id for d in p.dispositivos if (r := p.resultados.dispositivos.get(d.id)) and _v(r.falla_tierra)}
    filas, fp = [], condiciones.factor_potencia.valor
    for id_, lugar in espacios(p, t).items():
        r, h = p.resultados.tableros[id_], next(x for x in p.tableros if x.id == id_)
        demanda = _v(r.demanda_w)
        filas.append(["-".join(map(str, lugar)), id_, f"TABLERO {id_}", numero(demanda and fp and demanda / fp), "240", "AB", "2", numero(_v(r.interruptor_a)),
                      calibre(_v(r.calibre_fase)), calibre(_v(r.calibre_neutro)), calibre(_v(r.calibre_tierra)),
                      (condiciones.aislamiento_acometida.valor or condiciones.aislamiento.valor or REVISAR), REVISAR,
                      numero(h.longitud_alimentador_m.valor, 1), numero(_v(r.caida_pct), 2), "-"])
    for c in sorted((c for c in p.circuitos if c.tablero_id == t.id), key=lambda c: c.posiciones):
        r = p.resultados.circuitos[c.id]
        especial = " + ".join([*(["AFCI"] if _v(r.falla_arco) else []), *(["GFCI"] if c.id in gfci else [])]) or "-"
        va = c.carga_w.valor and condiciones.factor_potencia.valor and c.carga_w.valor / condiciones.factor_potencia.valor
        filas.append([
            "-".join(map(str, c.posiciones)), c.id, c.descripcion.upper(), "SIN CÁLCULO" if c.uso == "bano" else numero(va), str(c.volts), "".join(c.fases),
            str(len(c.fases)), numero(_v(r.interruptor_a)), calibre(_v(r.calibre_fase)), calibre(_v(r.calibre_neutro)), calibre(_v(r.calibre_tierra)),
            condiciones.aislamiento.valor or REVISAR, f"{r.tubo.valor} {condiciones.canalizacion.valor}" if _v(r.tubo) else REVISAR,
            numero(c.longitud_m.valor, 1), "-" if c.uso == "bano" else numero(_v(r.caida_pct), 2), especial])
    return filas


def resumen(p, condiciones) -> list[tuple[str, str]]:
    """Tabla B del reglamento: vivienda sin transformador propio."""
    t = p.tableros[0]
    r, fp = p.resultados.tableros[t.id], condiciones.factor_potencia.valor
    cargas = [c.carga_w.valor for c in p.circuitos if c.uso != "bano"]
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
    por_fase = {f: [c.carga_w.valor and c.carga_w.valor / len(c.fases) for c in p.circuitos if c.tablero_id in suyos and f in c.fases and c.uso != "bano"] for f in "AB"}
    r = p.resultados.tableros[t.id]

    def amperios(f: str) -> str:
        return numero(sum(por_fase[f]) / fp / 120 if fp and None not in por_fase[f] else None, 1)
    return [("CORRIENTE CONECTADA FASE A / B", f"{amperios('A')} / {amperios('B')} A"), ("CORRIENTE DEMANDADA", f"{numero(_v(r.corriente_a), 1)} A"),
            ("CORTOCIRCUITO DISPONIBLE", f"{numero(_v(r.capacidad_interruptiva_a))} A" if _v(r.capacidad_interruptiva_a) else REVISAR),
            *([("SUPRESOR DE SOBRETENSIONES", "SÍ" if _v(r.supresor_sobretensiones) else REVISAR)] if t.alimentado_por is None else [])]


def alturas(p) -> dict[str, float | None]:
    """La altura más usada de cada tipo en este plano; el equipo de trabajo puede tener las suyas."""
    vistas = {}
    for d in p.dispositivos:
        if d.altura_m.valor is not None:
            vistas.setdefault(d.tipo, []).append(d.altura_m.valor)
    return {k: t.altura_m if k not in vistas or t.altura_m in (m := statistics.multimode(vistas[k])) else m[0] for k, t in catalogo().tipos.items()}


def simbologia(p) -> list[tuple[str, str, str]]:
    """Tipo, nombre y altura de montaje de lo que se usó. Las alturas distintas a la habitual se rotulan en el plano."""
    usados, altura = {d.tipo for d in p.dispositivos} | {"tablero"}, alturas(p)
    return [(k, t.nombre.upper(), "EN EL CIELO" if not t.muro else "SEGÚN EQUIPO" if altura[k] is None else f"{numero(altura[k], 2)} m")
            for k, t in catalogo().tipos.items() if k in usados]


def notas(p, condiciones, supuestos: list[str]) -> list[str]:
    nombres = {"material_conductor": "MATERIAL", "aislamiento": "AISLAMIENTO", "temperatura_ambiente_c": "TEMPERATURA", "canalizacion": "TUBO",
               "caida_maxima_pct": "CAÍDA MÁXIMA", "factor_potencia": "FACTOR DE POTENCIA"}
    lista = [f"SEGÚN EL CÓDIGO ELÉCTRICO DE COSTA RICA ({NORMA.edicion.upper()}) Y EL REGLAMENTO DEL CFIA.",
             "TODAS LAS REGLAS DE CÁLCULO ESTÁN EN BORRADOR HASTA QUE UN INGENIERO LAS APRUEBE.",
             f"{REVISAR}: FALTA UN DATO O EL PROGRAMA NO PUEDE DECIDIRLO.",
             f"CIRCUITOS CON CONDUCTORES DE {(condiciones.material_conductor.valor or REVISAR).upper()}. LAS LONGITUDES SE MIDIERON EN EL PLANO.",
             "GFCI: PROTECCIÓN DE FALLA A TIERRA. AFCI: PROTECCIÓN DE FALLA POR ARCO.",
             "LAS RAYAS SOBRE CADA TRAMO SON SUS CONDUCTORES; LA LARGA ES LA TIERRA. NO INCLUYEN LOS RETORNOS DE LOS APAGADORES.",
             "LA FLECHA DE CADA CIRCUITO APUNTA A SU TABLERO. LA LÍNEA DISCONTINUA UNE EL APAGADOR CON SU LUZ."]
    if supuestos:
        lista.append(f"SUPUESTO POR FALTA DE DATOS: {', '.join(nombres[k] for k in supuestos)}.")
    return lista
