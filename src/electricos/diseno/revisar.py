"""Lo que le falta a la instalación: lo que impide aprobar y lo que conviene mirar."""
import math

from shapely import Polygon

from electricos.calc.reglas import cargar
from electricos.diseno.catalogo import CON_CIRCUITO, catalogo, clase
from electricos.diseno.paredes import Pared, hueco_maximo, recinto_de

NOMBRES = {"sala-comedor": "la sala comedor", "sala-tv": "la sala de TV", "cuarto-pilas": "el cuarto de pilas", "closet": "el clóset",
           "bano": "el baño", "cocina": "la cocina", "desayunador": "el desayunador", "comedor": "el comedor", "dormitorio": "el dormitorio",
           "sala": "la sala", "oficina": "la oficina", "cuarto-maquinas": "el cuarto de máquinas", "bodega": "la bodega", "cochera": "la cochera",
           "gradas": "las gradas", "pasillo": "el pasillo", "terraza": "la terraza", "balcon": "el balcón", "corredor": "el corredor",
           "patio": "el patio", "jardin": "el jardín"}


def revisar(p) -> list[dict]:
    reglas, lista = cargar(), []
    tipos = catalogo().tipos

    def nota(codigo: str, texto: str, *objetos: str, nivel: str | None = None, bloquea: bool = False, regla: str | None = None, cumple: bool | None = False):
        lista.append(dict(codigo=codigo, texto=texto, objetos=list(objetos), nivel_id=nivel, bloquea=bloquea, regla=regla, cumple=cumple))

    # Lo que haría incoherente el plano
    circuitos = {c.id: c for c in p.circuitos}
    if not p.tableros:
        nota("sin-area", "Ningún cuarto cerrado da el área para calcular los circuitos", bloquea=True)
    elif p.tableros[0].posicion is None:
        nota("sin-tablero", "Falta ubicar el tablero", bloquea=True)
    for t in p.tableros[1:]:
        if not any(c.tablero_id == t.id for c in p.circuitos):
            nota("tablero-vacio", f"El tablero {t.id} no alimenta ningún circuito", t.id, nivel=t.nivel_id, bloquea=True)
    for d in p.dispositivos:
        t = tipos.get(d.tipo)
        if clase(d.tipo) in CON_CIRCUITO and d.circuito_id is None:
            nota("sin-circuito", f"{t.nombre} sin circuito", d.id, nivel=d.nivel_id, bloquea=True)
        elif t and t.volts and d.circuito_id and circuitos[d.circuito_id].volts != t.volts:
            nota("otra-tension", f"{t.nombre} en un circuito de {circuitos[d.circuito_id].volts} V", d.id, nivel=d.nivel_id, bloquea=True)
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
        tomas, luces = ([d for d in suyos if clase(d.tipo) == k] for k in ("toma", "luz"))
        donde = NOMBRES.get(tipo, "un recinto")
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
                nota("lejos-lavatorio", f"En {donde} el tomacorriente está lejos del lavatorio", r.id, nivel=r.nivel_id, regla="tomas-lugares")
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
                nota("sin-apagador", f"Ningún apagador enciende la luz de {donde}", r.id, nivel=r.nivel_id, regla="iluminacion-minima")
        if tipo == "cocina":
            nota("encimera", "La encimera se supuso junto a la cocina y el fregadero. Compruebe esos tomacorrientes", r.id, nivel=r.nivel_id,
                 regla="tomas-encimera", cumple=None)

    # Toda la casa
    if p.requisitos.tipo_vivienda == "apartamento":
        con_detector = {d.recinto_id for d in p.dispositivos if clase(d.tipo) == "detector"}
        cuartos = {r.id for r in p.recintos if r.tipo.valor == "dormitorio"}
        for r in cuartos - con_detector:
            nota("sin-detector", "Falta un detector de humo en un dormitorio", r, nivel=next(x.nivel_id for x in p.recintos if x.id == r), regla="detectores-humo")
        if not con_detector - cuartos:
            nota("sin-detector", "Falta un detector de humo fuera de los dormitorios", regla="detectores-humo")
    exteriores = [d for d in p.dispositivos if d.tipo == "toma-exterior"]
    if len({round(d.rotacion_grados / 90) % 4 for d in exteriores}) < lugares["exteriores"]:
        nota("exteriores", "Falta un tomacorriente exterior al frente y otro atrás", regla="tomas-lugares")
    if not any(r.tipo.valor == "cuarto-pilas" for r in p.recintos):
        nota("lavanderia", "No hay cuarto de pilas. Compruebe dónde va el tomacorriente de la lavadora", regla="tomas-lugares", cumple=None)
    for codigo, texto in (("caja-telecom", "Falta la entrada de telecomunicaciones"), ("telecom", "Falta una salida de telecomunicaciones")):
        if not any(d.tipo == codigo for d in p.dispositivos):
            nota(codigo, texto, regla="telecomunicaciones")
    for t in (t for t in p.tableros if t.posicion):
        r = recinto_de(t.posicion, [r for r in p.recintos if r.nivel_id == t.nivel_id])
        if r and r.tipo.valor in reglas.valor("ubicacion-tablero", "prohibidos"):
            nota("tablero-prohibido", f"El tablero {t.id if len(p.tableros) > 1 else ''}".strip() + f" no puede ir en {NOMBRES[r.tipo.valor]}", t.id, nivel=t.nivel_id, regla="ubicacion-tablero")
        if t.alimentado_por is None and not any(d.tipo == "medidor" for d in p.dispositivos):
            nota("sin-medidor", "Ubique el medidor para calcular la caída de tensión de la acometida", nivel=t.nivel_id)
    if len(p.niveles) > 1:
        nota("plantas", "Entre plantas se supone que las esquinas de los planos coinciden. Compruebe las longitudes de los circuitos")
    return lista
