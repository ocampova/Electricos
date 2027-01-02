"""Lo que le falta a la instalación: lo que impide aprobar y lo que conviene mirar."""
import math

from shapely import Polygon

from electricos import unidades
from electricos.calc.reglas import cargar
from electricos.diseno.catalogo import CON_CIRCUITO, catalogo, clase
from electricos.diseno.edificio import de_dispositivo, es_apartamento, es_edificio, unidad_de
from electricos.diseno.paredes import Pared, hueco_maximo, recinto_de

NOMBRES = {"sala-comedor": "la sala comedor", "sala-tv": "la sala de TV", "cuarto-pilas": "el cuarto de pilas", "closet": "el clóset",
           "bano": "el baño", "cocina": "la cocina", "desayunador": "el desayunador", "comedor": "el comedor", "dormitorio": "el dormitorio",
           "sala": "la sala", "oficina": "la oficina", "cuarto-maquinas": "el cuarto de máquinas", "bodega": "la bodega", "cochera": "la cochera",
           "gradas": "las gradas", "pasillo": "el pasillo", "terraza": "la terraza", "balcon": "el balcón", "corredor": "el corredor",
           "patio": "el patio", "jardin": "el jardín"}


def revisar(p) -> list[dict]:
    reglas, lista = cargar(), []
    tipos, cuartos = catalogo().tipos, unidad_de(p)

    def nota(codigo: str, texto: str, *objetos: str, nivel: str | None = None, bloquea: bool = False, regla: str | None = None, cumple: bool | None = False):
        if edificio and cumple is None and (igual := next((h for h in lista if h["texto"] == texto), None)):
            igual["objetos"] += objetos  # lo mismo en cada apartamento se dice una vez
            return
        lista.append(dict(codigo=codigo, texto=texto, objetos=list(objetos), nivel_id=nivel, bloquea=bloquea, regla=regla, cumple=cumple))

    # Lo que haría incoherente el plano
    circuitos, edificio = {c.id: c for c in p.circuitos}, es_edificio(p)
    if not p.tableros:
        nota("sin-area", "Ningún cuarto cerrado da el área para calcular los circuitos", bloquea=True)
    for t in p.tableros:
        if t.alimentado_por in (None, unidades.PANEL) and t.id != unidades.PANEL and t.posicion is None:
            nota("sin-tablero", f"Falta ubicar el tablero{f' {unidades.rotulo(t.id)}' if edificio else ''}", *([t.id] if edificio else []), bloquea=True)
    for t in p.tableros[1:]:
        if t.id != unidades.PANEL and not any(c.tablero_id == t.id for c in p.circuitos):
            nota("tablero-vacio", f"El tablero {unidades.rotulo(t.id)} no alimenta ningún circuito", t.id, nivel=t.nivel_id, bloquea=True)
    for d in p.dispositivos:
        t = tipos.get(d.tipo)
        if clase(d.tipo) in CON_CIRCUITO and d.circuito_id is None:
            nota("sin-circuito", f"{t.nombre} sin circuito", d.id, nivel=d.nivel_id, bloquea=True)
        elif t and t.volts and d.circuito_id and circuitos[d.circuito_id].volts != t.volts:
            nota("otra-tension", f"{t.nombre} en un circuito de {circuitos[d.circuito_id].volts} V", d.id, nivel=d.nivel_id, bloquea=True)
        if edificio and d.circuito_id and (u := cuartos.get(d.recinto_id)) and u != (v := unidades.de_circuito(d.circuito_id)):
            de = "las áreas comunes" if v == unidades.COMUN else f"el apartamento {v}"
            nota("otro-apartamento", f"{t.nombre}: está en {'las áreas comunes' if u == unidades.COMUN else f'el apartamento {u}'} y su circuito es de {de}".replace("de el", "del"),
                 d.id, nivel=d.nivel_id, bloquea=True, regla="circuitos-comunes")
        if clase(d.tipo) == "apagador" and not d.controla:
            nota("no-controla", "Un apagador no controla ninguna luz", d.id, nivel=d.nivel_id, bloquea=True)
    con_salida = {d.circuito_id for d in p.dispositivos if clase(d.tipo) in CON_CIRCUITO}
    for c in p.circuitos:
        if c.id not in con_salida:
            nota("circuito-vacio", f"{c.descripcion} ({c.id}) no tiene ninguna salida en el plano", bloquea=True)

    # Cobertura por cuarto
    paredes_, lugares = reglas.por_id["tomas-paredes"].parametros, reglas.por_id["tomas-lugares"].parametros
    controladas = {i for d in p.dispositivos if clase(d.tipo) == "apagador" for i in d.controla}
    for r in p.recintos:
        suyos, tipo = [d for d in p.dispositivos if d.recinto_id == r.id], r.tipo.valor
        tomas, luces = ([d for d in suyos if clase(d.tipo) == k and d.tipo not in ("luz-emergencia", "extractor")] for k in ("toma", "luz"))
        donde = NOMBRES.get(tipo, "un recinto") + (f" ({'común' if r.unidad.valor == unidades.COMUN else r.unidad.valor})" if edificio else "")
        if tipo in paredes_["recintos"]:
            w = Pared(Polygon(r.poligono), [a for a in p.aberturas if a.nivel_id == r.nivel_id])
            s = [w.lugar(d.posicion) for d in tomas if (d.altura_m.valor or 0) <= 1.7]
            s += [x + w.largo for x in s]
            peor = max((hueco_maximo(s, t) for t in w.tramos() if t[1] - t[0] >= paredes_["tramo_min_m"]), default=0)
            if peor > paredes_["alcance_m"] + 0.01:
                cuanto = "sin tomacorriente" if peor == math.inf else f"a {peor:.1f} m del tomacorriente más cercano".replace(".", ",")
                nota("pared-lejos", f"En {donde} hay pared {cuanto}", r.id, nivel=r.nivel_id, regla="tomas-paredes")
        if tipo == "bano":
            lavatorio = next((m.posicion for m in p.muebles if m.recinto_id == r.id and m.tipo == "lavatorio"), None)
            if not tomas:
                nota("sin-toma", f"Falta un tomacorriente en {donde}", r.id, nivel=r.nivel_id, regla="tomas-lugares")
            elif lavatorio and min(math.dist(d.posicion, lavatorio) for d in tomas) > lugares["lavatorio_a_m"] + 0.25:  # medio lavatorio
                nota("lejos-lavatorio", f"En {donde} el tomacorriente está lejos del lavamanos", r.id, nivel=r.nivel_id, regla="tomas-lugares")
            elif lavatorio is None:
                nota("sin-lavatorio", f"En {donde} el plano no deja ver el lavamanos: compruebe que el tomacorriente y la luz queden junto a él", r.id, nivel=r.nivel_id)
            duchas = [m.posicion for m in p.muebles if m.recinto_id == r.id and m.tipo == "ducha"]
            for d in tomas:
                if any(math.dist(d.posicion, q) < lugares["ducha_a_m"] - 0.01 for q in duchas):
                    nota("toma-en-ducha", f"En {donde} hay un tomacorriente en la ducha: páselo junto al lavamanos", d.id, nivel=r.nivel_id, regla="tomas-lugares")
            if lavatorio and luces and min(math.dist(d.posicion, lavatorio) for d in luces) > 1:
                nota("sin-luz-lavatorio", f"En {donde} falta una luz sobre el lavamanos", r.id, nivel=r.nivel_id, regla="iluminacion-minima")
        elif tipo in ("cuarto-pilas", "cochera") and not tomas:
            nota("sin-toma", f"Falta un tomacorriente en {donde}", r.id, nivel=r.nivel_id, regla="tomas-lugares")
        elif tipo == "pasillo" and not tomas:
            x0, y0, x1, y1 = Polygon(r.poligono).bounds
            if max(x1 - x0, y1 - y0) >= lugares["pasillo_desde_m"]:
                nota("sin-toma", f"Falta un tomacorriente en {donde}", r.id, nivel=r.nivel_id, regla="tomas-lugares")
        if tipo not in reglas.valor("iluminacion-minima", "sin_luz") and not (r.exterior.valor and tipo == "patio"):
            if not luces:
                nota("sin-luz", f"Falta una luz en {donde}", r.id, nivel=r.nivel_id, regla="iluminacion-minima")
            elif not {d.id for d in luces} & controladas:
                nota("sin-apagador", f"Ningún apagador enciende la luz de {donde}".replace(" de el ", " del "), r.id, nivel=r.nivel_id, regla="iluminacion-minima")
        if tipo == "cocina" and not {m.tipo for m in p.muebles if m.recinto_id == r.id} >= {"cocina", "fregadero"}:
            nota("encimera", "La encimera se supuso junto a la cocina y el fregadero. Compruebe esos tomacorrientes", r.id, nivel=r.nivel_id,
                 regla="tomas-encimera", cumple=None)

    # Toda la casa, o cada apartamento
    de = de_dispositivo(p) if edificio else {}
    sin_pilas = []
    for u in unidades.apartamentos(p.recintos) or [None]:
        recintos, suyos = ([x for x in lista_ if u is None or de_quien(x) == u] for lista_, de_quien in ((p.recintos, lambda r: r.unidad.valor), (p.dispositivos, lambda d: de.get(d.id))))
        en = f" en el apartamento {u}" if u else ""
        if es_apartamento(p):
            con_detector = {d.recinto_id for d in suyos if clase(d.tipo) == "detector"}
            dormitorios = {r.id: r.nivel_id for r in recintos if r.tipo.valor == "dormitorio"}
            for r in sorted(dormitorios.keys() - con_detector):
                nota("sin-detector", f"Falta un detector de humo en un dormitorio{f' del apartamento {u}' if u else ''}", r, nivel=dormitorios[r], regla="detectores-humo")
            if not con_detector - dormitorios.keys():
                nota("sin-detector", f"Falta un detector de humo fuera de los dormitorios{en}", regla="detectores-humo")
        if u is None:
            exteriores = [d for d in suyos if d.tipo == "toma-exterior"]
            if len({round(d.rotacion_grados / 90) % 4 for d in exteriores}) < lugares["exteriores"]:
                nota("exteriores", "Falta un tomacorriente exterior al frente y otro atrás", regla="tomas-lugares")
        de_ropa = {c.id for c in p.circuitos if c.uso == "lavanderia"}
        if not any(r.tipo.valor == "cuarto-pilas" for r in recintos) and not any(d.circuito_id in de_ropa for d in suyos):
            sin_pilas.append(u)
        for codigo, texto in (("caja-telecom", "Falta la entrada de telecomunicaciones"), ("telecom", "Falta una salida de telecomunicaciones")):
            if not any(d.tipo == codigo for d in suyos):
                nota(codigo, texto + en, regla="telecomunicaciones")
    if sin_pilas:
        en = f" en {'el apartamento' if len(sin_pilas) == 1 else 'los apartamentos'} {', '.join(sin_pilas[:-1])}{' y ' * (len(sin_pilas) > 1)}{sin_pilas[-1]}" if edificio else ""
        nota("lavanderia", f"No hay cuarto de pilas{en}. Compruebe dónde va el tomacorriente de la lavadora", regla="tomas-lugares", cumple=None)
    if edificio:
        con_emergencia = {d.recinto_id for d in p.dispositivos if d.tipo == "luz-emergencia"}
        for r in p.recintos:
            if r.unidad.valor == unidades.COMUN and r.tipo.valor in ("pasillo", "gradas") and r.id not in con_emergencia:
                nota("sin-emergencia", f"Falta una lámpara de emergencia en {NOMBRES[r.tipo.valor]} común", r.id, nivel=r.nivel_id)
    for t in (t for t in p.tableros if t.posicion or t.id == unidades.PANEL):
        r = t.id != unidades.PANEL and recinto_de(t.posicion, [r for r in p.recintos if r.nivel_id == t.nivel_id])
        if r and r.tipo.valor in reglas.valor("ubicacion-tablero", "prohibidos"):
            nota("tablero-prohibido", f"El tablero {unidades.rotulo(t.id) if len(p.tableros) > 1 else ''}".strip() + f" no puede ir en {NOMBRES[r.tipo.valor]}", t.id, nivel=t.nivel_id, regla="ubicacion-tablero")
        if edificio and t.alimentado_por is None and not any(d.tipo == "medidor" for d in p.dispositivos):
            nota("sin-medidor", "Ubique el panel de medidores: ahí empieza el cable de cada apartamento", nivel=t.nivel_id)
    if len(p.niveles) > 1:
        nota("plantas", "Entre plantas se supone que las esquinas de los planos coinciden. Compruebe las longitudes de los circuitos")
    return lista
