"""Detalles de la acometida, de la zanja y de la puesta a tierra. Los calibres salen del cálculo; las alturas y las varillas, de las reglas."""
import math

from ezdxf.enums import TextEntityAlignment as TA

from electricos import unidades
from electricos.calc.base import con_supuestos
from electricos.calc.motor import Motor
from electricos.calc.reglas import cargar
from electricos.diseno.catalogo import catalogo
from electricos.diseno.cuadros import REVISAR, alimentacion, calibre, numero
from electricos.diseno.edificio import es_apartamento, es_edificio
from electricos.diseno.lienzo import Lienzo
from electricos.modelo import Dato, Proyecto

ALTO = 6.0  # m, cada uno
CAPA = "detalles"
L = 0.1


def puesta_a_tierra(z: Lienzo, p: Proyecto) -> None:
    """Hacia abajo desde (0, 0): a la izquierda el corte, a la derecha la planta."""
    c, r = cargar().por_id["criterio-tierra"].parametros, p.resultados.tableros[p.tableros[0].id].calibre_tierra
    cable, n = calibre(r.valor if r else None), c["apartamento" if es_apartamento(p) else "casa"]
    pedestal = not es_apartamento(p) and not es_edificio(p)
    largo, separa = numero(c["largo_m"], 2), numero(c["separacion_m"], 2)

    def txt(s: str, q, alto: float = L, al: TA = TA.MIDDLE_LEFT) -> None:
        z.texto(s, q, alto, CAPA, al, color=1 if REVISAR in s else 256)

    def linea(*q, **k) -> None:
        z.linea(*q, capa=CAPA, **k)
    txt("DETALLE DE PUESTA A TIERRA, SIN ESCALA", (0, -0.12), L * 1.4)
    # Corte: tablero, cable, registro y varilla
    linea((0.3, -0.6), (1.1, -0.6), (1.1, -1.4), (0.3, -1.4), cerrar=True)
    txt("PM" if es_edificio(p) else "TABLERO", (0.7, -1), al=TA.MIDDLE_CENTER)
    linea((0, -2), (4.6, -2), grosor=50)
    txt("NIVEL DEL TERRENO", (0, -1.86), 0.08)
    linea((1.7, -2), (1.7, -2.6)), linea((2.3, -2), (2.3, -2.6))  # registro
    linea((0.7, -1.4), (0.7, -2.3), (2, -2.3))
    linea((1.97, -2.2), (2.03, -2.2), (2.03, -4.6), (2, -4.7), (1.97, -4.6), cerrar=True)
    z.circulo((2, -2.3), 0.08, CAPA)
    txt(f"CABLE DE COBRE {cable}", (0.85, -1.65))
    txt("REGISTRO CON TAPA", (2.45, -2.25))
    txt("CONECTOR CERTIFICADO", (2.45, -2.45))
    txt(f"VARILLA DE COBRE DE {numero(c['diametro_mm'])} mm x {largo} m", (2.25, -3.5))
    # Planta
    x, y = 8.2, -3
    lado = 1.8
    puntas = [(x - lado / 2, y), (x + lado / 2, y)] if n == 2 else [
        (x + lado / math.sqrt(3) * math.cos(math.pi / 2 + 2 * math.pi * k / n), y + lado / math.sqrt(3) * math.sin(math.pi / 2 + 2 * math.pi * k / n)) for k in range(n)]
    linea(*puntas, cerrar=n > 2)
    for q in puntas:
        z.circulo(q, 0.09, CAPA)
    abajo = min(q[1] for q in puntas)
    txt("PLANTA", (x, -0.75), al=TA.MIDDLE_CENTER)
    txt(f"{separa} m ENTRE VARILLAS", (x, abajo - 0.3), al=TA.MIDDLE_CENTER)
    txt(f"{n} VARILLAS UNIDAS CON CABLE DESNUDO {cable}", (x, abajo - 0.5), al=TA.MIDDLE_CENTER)
    if pedestal:
        txt(f"ADEMÁS, {c['pedestal']} VARILLA IGUAL EN EL PEDESTAL DEL MEDIDOR, CON CABLE {cable}", (0, -5.1))
        txt("EL NEUTRO SE UNE CON LA TIERRA EN EL INTERRUPTOR PRINCIPAL DEL PEDESTAL. EN EL TABLERO VAN SEPARADOS.", (0, -5.3), alto=0.08)


def tubo_de(p: Proyecto, canal: str) -> str:
    """Los conductores de la acometida en otro tipo de tubo: metálico donde queda expuesto, PVC donde va enterrado."""
    r = p.resultados.tableros[p.tableros[0].id]
    fase, neutro = (x.valor if x else None for x in (r.calibre_fase, r.calibre_neutro))
    if not fase or not neutro:
        return REVISAR
    condiciones = con_supuestos(p.requisitos.condiciones)[0].model_copy(update={"canalizacion": Dato[str](valor=canal, estado="propuesto", origen="detalle")})
    m = Motor(p.requisitos.servicio, condiciones)
    tubo, _ = m.tubo(m.acometida, [fase, fase, *([neutro] if neutro != "no lleva" else [])])
    return f"{tubo} {canal}" if tubo else REVISAR


def _pedestal(z: Lienzo, p: Proyecto) -> None:
    """El de una casa: el medidor y el principal en un pedestal junto a la calle, y de ahí enterrado hasta el tablero."""
    regla, c = cargar().por_id["acometida-aerea"].parametros, cargar().por_id["criterio-acometida"].parametros
    condiciones, t = con_supuestos(p.requisitos.condiciones)[0], p.tableros[0]
    r, (menor, mayor) = p.resultados.tableros[t.id], regla["medidor_m"]
    puesta = next((d.altura_m.valor for d in p.dispositivos if d.tipo == "medidor"), None)
    piso, k, x = -4.6, 1.3, 2.4

    def y(m: float) -> float:
        return piso + m * k

    def txt(s: str, q, al: TA = TA.MIDDLE_LEFT, alto: float = L) -> None:
        z.texto(s, q, alto, CAPA, al, color=1 if REVISAR in s else 256)

    def linea(*q, **o) -> None:
        z.linea(*q, capa=CAPA, **o)
    m = puesta or (menor + mayor) / 2
    txt("DETALLE DE LA ACOMETIDA EN PEDESTAL, SIN ESCALA", (0, -0.12), alto=L * 1.4)
    linea((0, piso), (12, piso), grosor=50)
    txt("NIVEL DEL TERRENO", (9.9, piso + 0.14), alto=0.08)
    linea((0.7, piso + 0.5), (0.7, piso - 0.5), tipo="DASHED")
    txt("LÍNEA DE", (0.7, piso + 0.78), TA.MIDDLE_CENTER, 0.08)
    txt("PROPIEDAD", (0.7, piso + 0.63), TA.MIDDLE_CENTER, 0.08)
    linea((0.7, piso - 0.62), (x - 0.7, piso - 0.62))
    for q in (0.7, x - 0.7):
        linea((q - 0.06, piso - 0.68), (q + 0.06, piso - 0.56))
    txt(f"{numero(c['propiedad_m'], 2)} m MÁXIMO", (0, piso - 0.84), alto=0.08)
    # El pedestal
    linea((x - 0.7, piso - 0.35), (x + 0.7, piso - 0.35), (x + 0.7, y(2.2)), (x - 0.7, y(2.2)), cerrar=True, grosor=50)
    linea((x - 0.85, y(2.2)), (x + 0.85, y(2.2)), (x + 0.85, y(2.2) + 0.12), (x - 0.85, y(2.2) + 0.12), cerrar=True)
    linea((x - 0.4, y(m) - 0.4), (x + 0.4, y(m) - 0.4), (x + 0.4, y(m) + 0.4), (x - 0.4, y(m) + 0.4), cerrar=True)
    z.circulo((x, y(m)), 0.26, CAPA)
    txt("M", (x, y(m)), TA.MIDDLE_CENTER, L * 1.4)
    linea((x - 0.3, y(m) - 0.65), (x + 0.3, y(m) - 0.65), (x + 0.3, y(m) - 1.2), (x - 0.3, y(m) - 1.2), cerrar=True)
    amperios = r.interruptor_a.valor
    txt(f"2P-{numero(amperios)}", (x, y(m) - 0.92), TA.MIDDLE_CENTER, 0.08)
    linea((x, y(m) - 0.4), (x, y(m) - 0.65))
    linea((x, y(2.2) + 0.12), (x, y(m) + 0.4), tipo="DASHED")
    linea((x + 0.12, y(m) - 1.2), (x + 0.12, piso - 0.6), (12, piso - 0.6), grosor=50)
    # La varilla
    linea((x - 0.12, y(m) - 1.2), (x - 0.12, piso - 0.2), (x + 1.3, piso - 0.2))
    linea((x + 1.27, piso - 0.1), (x + 1.33, piso - 0.1), (x + 1.33, piso - 1.15), (x + 1.3, piso - 1.25), (x + 1.27, piso - 1.15), cerrar=True)
    txt(f"VARILLA DE TIERRA, CABLE {calibre(r.calibre_tierra.valor if r.calibre_tierra else None)}", (x + 1.5, piso - 0.95), alto=0.08)
    txt(f"AL TABLERO {unidades.rotulo(t.id)}: {alimentacion(r, condiciones, True)}, ENTERRADO", (x + 1.5, piso - 0.46), alto=0.08)
    rotulos = ((y(2.2) + 0.06, "PEDESTAL DE CONCRETO, FRENTE A LA CALLE, PROTEGIDO DE LA LLUVIA", ""),
               (y(m), f"MEDIDOR, {f'A {numero(puesta, 2)} m' if puesta else f'AL CENTRO, DE {numero(menor, 2)} A {numero(mayor, 2)} m DE ALTO'}"
                + (f". {REVISAR}" if puesta is not None and not menor <= puesta <= mayor else ""), "FÁCIL DE LEER DESDE LA CALLE"),
               (y(m) - 0.92, f"INTERRUPTOR PRINCIPAL 2P-{numero(amperios)}{' A' if amperios else ''}, INCORPORADO, CAJA NEMA 3R", "AQUÍ SE UNEN EL NEUTRO Y LA TIERRA"))
    for (h, s, otro), desde in zip(rotulos, (0.85, 0.4, 0.3)):
        linea((x + desde, h), (x + 1.4, h))
        txt(s, (x + 1.5, h + (0.08 if otro else 0)))
        if otro:
            txt(otro, (x + 1.5, h - 0.1), alto=0.08)
    txt(f"SI LOS CABLES LLEGAN POR EL AIRE: CONDULETA A {numero(regla['conduleta_min_m'], 2)} m O MÁS, TUBO {tubo_de(p, regla['tubo_expuesto'])}", (x + 1.5, y(2.2) + 0.55), alto=0.08)
    txt(f"DEJAR {regla['sobrante_cm']} cm DE CABLE PARA CONECTAR", (x + 1.5, y(2.2) + 0.38), alto=0.08)


def acometida(z: Lienzo, p: Proyecto) -> None:
    """Dónde llegan los cables, hacia abajo desde (0, 0)."""
    if not es_edificio(p) and not es_apartamento(p):
        return _pedestal(z, p)
    regla, tele = cargar().por_id["acometida-aerea"].parametros, cargar().por_id["criterio-telecom"].parametros
    condiciones, t = con_supuestos(p.requisitos.condiciones)[0], p.tableros[0]
    r, canal = p.resultados.tableros[t.id], condiciones.canalizacion.valor or REVISAR
    cuantos = sum(h.alimentado_por == unidades.PANEL for h in p.tableros)
    menor, mayor = cargar().valor("medidores-varios", "altura_m") if cuantos else regla["medidor_m"]
    puesta = next((d.altura_m.valor for d in p.dispositivos if d.tipo == "medidor"), None)
    piso, k = -5, 1.2  # lo que mide un metro en el dibujo

    def y(m: float) -> float:
        return piso + m * k

    def txt(s: str, q, al: TA = TA.MIDDLE_LEFT, alto: float = L) -> None:
        z.texto(s, q, alto, CAPA, al, color=1 if REVISAR in s else 256)

    def linea(*q, **o) -> None:
        z.linea(*q, capa=CAPA, **o)

    def cota(x: float, a: float, b: float, s: str) -> None:
        linea((x, y(a)), (x, y(b)))
        for m in (a, b):
            linea((x - 0.08, y(m) - 0.08), (x + 0.08, y(m) + 0.08))
        txt(s, (x + 0.12, (y(a) + y(b)) / 2))

    def conduleta(x: float, m: float) -> None:
        z.circulo((x, y(m)), 0.09, CAPA)
        z.arco((x + 0.09, y(m)), (x + 0.7, y(m) + 0.35), CAPA, curva=0.3)
    txt("DETALLE DE LA ACOMETIDA, SIN ESCALA", (0, -0.12), alto=L * 1.4)
    linea((0, piso), (12, piso), grosor=50)
    txt("NIVEL DEL PISO", (0, piso + 0.14), alto=0.08)
    linea((3, piso), (3, y(2.7)), (7, y(2.7)), (7, piso))
    txt("PARED", (3.1, y(2.7) - 0.14), alto=0.08)
    # Electricidad
    alta, medidor, x = regla["conduleta_min_m"], puesta or (menor + mayor) / 2, 5.6
    conduleta(x, alta)
    linea((x, y(alta) - 0.09), (x, y(medidor) + 0.35), grosor=50)
    linea((x - 0.35, y(medidor) - 0.35), (x + 0.35, y(medidor) - 0.35), (x + 0.35, y(medidor) + 0.35), (x - 0.35, y(medidor) + 0.35), cerrar=True)
    z.circulo((x, y(medidor)), 0.24, CAPA)
    txt("M", (x, y(medidor)), TA.MIDDLE_CENTER, L * 1.4)
    if cuantos:
        for i, s in enumerate(("PANEL DE", f"{cuantos} MEDIDORES Y", "PROTECCIONES")):
            txt(s, (x - 0.45, y(medidor) + 0.15 - 0.15 * i), TA.MIDDLE_RIGHT, 0.08)
    linea((x, y(medidor) - 0.35), (x, y(medidor) - 0.6))
    linea((x, y(medidor) - 1), (x, piso - 0.4), (12, piso - 0.4), grosor=50)
    txt("CONDULETA DE LA ACOMETIDA ELÉCTRICA", (x + 0.8, y(alta) + 0.35))
    txt(f"TUBO EXPUESTO {tubo_de(p, regla['tubo_expuesto'])}, O MAYOR SI LO PIDE LA COMPAÑÍA", (x + 0.8, y(alta) + 0.15), alto=0.08)
    txt("A LOS TABLEROS: VER LA TABLA DE MEDIDORES" if cuantos else f"AL TABLERO {unidades.rotulo(t.id)}: {alimentacion(r, condiciones, True)}", (x + 0.15, piso - 0.24), alto=0.08)
    txt(f"DEJAR {regla['sobrante_cm']} cm DE CABLE FUERA", (x + 0.8, y(alta) - 0.18), alto=0.08)
    # Junto al medidor, como en los planos de la oficina y la guía de la compañía. El tablero lleva además el suyo.
    linea((x - 0.25, y(medidor) - 0.6), (x + 0.25, y(medidor) - 0.6), (x + 0.25, y(medidor) - 1), (x - 0.25, y(medidor) - 1), cerrar=True)
    for i, s in enumerate(("INTERRUPTOR", "PRINCIPAL", f"2P-{numero(r.interruptor_a.valor)}{' A' if r.interruptor_a.valor else ''}", "NEMA 3R")):
        txt(s, (x - 0.32, y(medidor) - 0.65 - 0.15 * i), TA.MIDDLE_RIGHT, 0.08)
    txt("D", (x, y(medidor) - 0.8), TA.MIDDLE_CENTER)
    # Telecomunicaciones
    x = 4
    conduleta(x, alta - 0.25)
    linea((x, y(alta - 0.25) - 0.09), (x, piso - 0.4), (0, piso - 0.4))
    txt("CONDULETA DE", (x - 0.25, y(alta) + 0.1), TA.MIDDLE_RIGHT)
    txt("TELECOMUNICACIONES", (x - 0.25, y(alta) - 0.08), TA.MIDDLE_RIGHT)
    txt(f"AL GABINETE: {tele['entrada']},", (0, piso - 0.24), alto=0.08)
    txt(f"TUBO {tele['tubo_entrada']} {canal}", (0, piso - 0.56), alto=0.08)
    # Alturas
    linea((5.7, y(alta)), (9.9, y(alta)), tipo="DASHED")
    linea((5.95, y(medidor)), (7.9, y(medidor)), tipo="DASHED")
    cota(7.8, 0, medidor, f"{numero(puesta, 2)} m" if puesta else "AL CENTRO")
    cota(9.8, 0, alta, f"{numero(alta, 2)} m MÍNIMO")
    fuera = puesta is not None and not menor <= puesta <= mayor
    txt(f"DE {numero(menor, 2)} A {numero(mayor, 2)} m{f'. {REVISAR}' if fuera else ''}", (7.92, y(medidor / 2) - 0.18), alto=0.08)


def zanja(z: Lienzo, p: Proyecto) -> None:
    """Corte de la zanja, hacia abajo desde (0, 0), a escala 1:10 en la lámina a 1:50."""
    minimo, c, tele = (cargar().por_id[i].parametros for i in ("enterrado-minimo", "criterio-zanja", "criterio-telecom"))
    cubre, k = max(c["cubierta_m"], minimo["casa_m"]), 5  # lo que mide un metro en el dibujo
    radio = 0.02
    x0, suelo = 2.6, -0.9
    hondo, ancho = cubre + 2 * radio + c["fondo_m"], 2 * c["borde_m"] + 4 * radio + c["separacion_m"]
    luz, voz = c["borde_m"] + radio, ancho - c["borde_m"] - radio

    def q(x: float, y: float) -> tuple[float, float]:
        """De metros en la zanja, con `y` hacia abajo, al dibujo."""
        return x0 + x * k, suelo - y * k

    def txt(s: str, lugar, al: TA = TA.MIDDLE_LEFT, alto: float = L) -> None:
        z.texto(s, lugar, alto, CAPA, al, color=1 if REVISAR in s else 256)

    def linea(*puntos, **o) -> None:
        z.linea(*puntos, capa=CAPA, **o)

    def cota(a, b, s: str, lugar, al: TA) -> None:
        linea(a, b)
        for u in (a, b):
            linea((u[0] - 0.06, u[1] - 0.06), (u[0] + 0.06, u[1] + 0.06))
        txt(s, lugar, al)
    txt("DETALLE DE ZANJA, SI LA ACOMETIDA VA ENTERRADA, ESCALA 1:10", (0, -0.12), alto=L * 1.4)
    linea((x0 - 1.6, suelo), q(0, 0), q(0, hondo), q(ancho, hondo), q(ancho, 0), (q(ancho, 0)[0] + 1.6, suelo), grosor=50)
    txt("NIVEL DEL TERRENO", (0, suelo + 0.14), alto=0.08)
    cinta = cubre - minimo["cinta_m"]
    linea(q(0.03, cinta), q(ancho - 0.03, cinta), tipo="DASHED", grosor=50)
    for x in (luz, voz):
        z.circulo(q(x, cubre + radio), radio * k, CAPA)
    # Medidas
    izquierda, derecha, abajo = x0 - 0.5, q(ancho, 0)[0] + 0.5, q(0, hondo)[1] - 0.35
    cota((izquierda, suelo), (izquierda, q(0, cubre)[1]), f"{numero(cubre, 2)} m", (izquierda - 0.12, q(0, cubre / 2)[1]), TA.MIDDLE_RIGHT)
    cota((derecha, suelo), (derecha, q(0, hondo)[1]), f"{numero(hondo, 2)} m", (derecha + 0.12, q(0, hondo * 0.2)[1]), TA.MIDDLE_LEFT)
    cota((q(luz + radio, 0)[0], abajo), (q(voz - radio, 0)[0], abajo), f"{numero(c['separacion_m'], 2)} m", ((q(luz, 0)[0] + q(voz, 0)[0]) / 2, abajo - 0.16), TA.MIDDLE_CENTER)
    cota((q(0, 0)[0], abajo - 0.45), (q(ancho, 0)[0], abajo - 0.45), f"{numero(ancho, 2)} m", (q(ancho / 2, 0)[0], abajo - 0.61), TA.MIDDLE_CENTER)
    # Rótulos
    r = derecha + 1.3
    for x, y, renglones in ((ancho - 0.03, cinta, ("CINTA DE AVISO DE PELIGRO ELÉCTRICO",)),
                            (ancho * 0.8, cinta + minimo["cinta_m"] * 0.45, (f"RELLENO COMPACTADO AL {c['compactacion_pct']} %",)),
                            (voz + radio, cubre + radio, (f"TELECOMUNICACIONES: TUBO {tele['tubo_entrada']} PVC",))):
        linea(q(x, y), (r - 0.1, q(0, y)[1]))
        for i, s in enumerate(renglones):
            txt(s, (r, q(0, y)[1] - 0.18 * i))
    linea(q(luz, cubre + 2 * radio), (q(luz, 0)[0], abajo - 0.9), (r - 0.1, abajo - 0.9))
    txt(f"ACOMETIDA ELÉCTRICA: TUBO {tubo_de(p, 'PVC')}", (r, abajo - 0.9))
    txt(f"SOBRE EL TUBO: MÍNIMO {numero(minimo['casa_m'], 2)} m EN LA CASA Y {numero(minimo['calle_m'], 2)} m BAJO CALLE", (0, abajo - 1.25), alto=0.08)


ALTO_CONEXION = 5.2
PREVISION = "neutro de previsión"
CABLES = {PREVISION: (8, "NEUTRO: BLANCO"), "fase": (1, "FASE: ROJO O AZUL"), "retorno": (30, "RETORNO: NEGRO"), "neutro": (8, "NEUTRO: BLANCO"), "tierra": (3, "TIERRA: VERDE")}


def _conexion(z: Lienzo, p: Proyecto, titulo: str, aparato: str, bornes: dict[str, tuple[tuple[float, float], str]]) -> None:
    """Una caja abierta con su aparato: de qué cable a qué borne, y la tierra unida a la caja y al aparato."""
    canal = con_supuestos(p.requisitos.condiciones)[0].canalizacion.valor or REVISAR

    def txt(s: str, q, al: TA = TA.MIDDLE_LEFT, alto: float = L) -> None:
        z.texto(s, q, alto, CAPA, al, color=1 if REVISAR in s else 256)

    def linea(*q, **k) -> None:
        z.linea(*q, capa=CAPA, **k)

    def cable(cual: str, *q) -> None:
        linea(*q, grosor=50, color=CABLES[cual][0])
    txt(titulo, (0, -0.12), alto=L * 1.4)
    linea((3, -1.2), (6, -1.2), (6, -4.4), (3, -4.4), cerrar=True, grosor=50)  # la caja
    for x in (4.2, 4.8):
        linea((x, -0.6), (x, -1.3))
    linea((4.1, -1.05), (4.9, -1.05), (4.9, -1.3), (4.1, -1.3), cerrar=True)
    linea((4.1, -2.2), (4.9, -2.2), (4.9, -3.7), (4.1, -3.7), cerrar=True)  # el aparato
    txt(aparato, (4.5, -2.95), TA.MIDDLE_CENTER, 0.08)
    # La tierra: empalme, tornillo de la caja y borne del aparato
    empalme, caja, borne = (3.5, -1.8), (3.35, -4.1), (4.5, -3.7)
    cable("tierra", (4.3, -0.6), (4.3, -1.5), empalme)
    cable("tierra", empalme, (3.35, -2.1), caja)
    cable("tierra", empalme, (3.7, -2.1), (3.7, -4), (4.5, -4), borne)
    for q in (empalme, caja, borne):
        z.circulo(q, 0.06, CAPA)
    for i, (cual, (q, dice)) in enumerate(bornes.items()):
        x = 4.5 + 0.17 * i
        lado = 1 if q[0] > 4.5 else -1
        cable(cual, (x, -0.6), (x, -1.7 - 0.12 * i), (q[0] + 0.3 * lado, -2 - 0.12 * i), (q[0] + 0.3 * lado, q[1]), q)
        z.circulo(q, 0.06, CAPA)
        if lado > 0:
            linea((q[0] + 0.36, q[1]), (6.3, q[1]))
            txt(dice, (6.4, q[1]))
        else:
            linea((q[0] - 0.36, q[1]), (2.7, q[1]))
            txt(dice, (2.6, q[1]), TA.MIDDLE_RIGHT)
    for q, y, dice, lado in ((empalme, -1.8, "CONECTOR DE EMPALME", -1), (caja, -4.1, "TIERRA A LA CAJA, SI ES METÁLICA", -1), (borne, -4.7, "TIERRA AL APARATO", 1)):
        if lado < 0:
            linea((q[0] - 0.06, q[1]), (2.7, y))
            txt(dice, (2.6, y), TA.MIDDLE_RIGHT)
        else:
            linea((q[0] + 0.05, q[1] - 0.05), (4.9, y), (6.3, y))
            txt(dice, (6.4, y))
    txt(f"TUBO {canal} CON SU CONECTOR", (5, -0.8))
    for i, cual in enumerate(["fase", *[c for c in bornes if c != "fase"], "tierra"]):
        linea((9.6, -0.8 - 0.25 * i), (10.2, -0.8 - 0.25 * i), grosor=50, color=CABLES[cual][0])
        txt(CABLES[cual][1], (10.3, -0.8 - 0.25 * i), alto=0.08)
    txt("DEJAR AL MENOS 15 cm DE CABLE LIBRE EN CADA CAJA", (0, -5), alto=0.08)


def conexion_apagador(z: Lienzo, p: Proyecto) -> None:
    _conexion(z, p, "DETALLE DE CONEXIÓN DE APAGADORES, SIN ESCALA", "APAGADOR", {"fase": ((4.9, -2.5), "LLEGA LA FASE"), "retorno": ((4.9, -3.3), "SALE EL RETORNO A LA LUZ"), PREVISION: ((4.1, -2.7), "NEUTRO DE PREVISIÓN, CON TAPÓN")})


def conexion_toma(z: Lienzo, p: Proyecto) -> None:
    _conexion(z, p, "DETALLE DE CONEXIÓN DE TOMACORRIENTES, SIN ESCALA", "TOMA", {"fase": ((4.9, -2.7), "FASE AL BORNE DORADO"), "neutro": ((4.1, -2.7), "NEUTRO AL BORNE PLATEADO")})


ALTO_PATRON = 5.4


def _trazos(z: Lienzo):
    def txt(s: str, q, al: TA = TA.MIDDLE_LEFT, alto: float = L) -> None:
        z.texto(s, q, alto, CAPA, al, color=1 if REVISAR in s else 256)

    def linea(*q, **k) -> None:
        z.linea(*q, capa=CAPA, **k)

    def caja(x: float, y: float, w: float, h: float, **k) -> None:
        linea((x, y), (x + w, y), (x + w, y - h), (x, y - h), cerrar=True, **k)
    return txt, linea, caja


def prevista_tv(z: Lienzo, p: Proyecto) -> None:
    """Las salidas detrás de un televisor de pared, y el bajante que esconde los cables."""
    txt, linea, caja = _trazos(z)
    alta = next((d.altura_m.valor for d in p.dispositivos if d.tipo == "toma-tv"), None) or catalogo().tipos["toma-tv"].altura_m
    baja, piso, k = catalogo().tipos["toma"].altura_m, -4.7, 1.9
    txt("DETALLE DE PREVISTAS PARA TELEVISOR DE PARED, SIN ESCALA", (0, -0.12), alto=L * 1.4)
    linea((0, piso), (6.4, piso), grosor=50)
    txt("NIVEL DEL PISO", (0, piso - 0.14), alto=0.08)
    arriba, abajo = piso + alta * k, piso + baja * k
    caja(1.3, arriba + 0.65, 3.4, 1.7, tipo="DASHED")
    txt("TELEVISOR", (3, arriba - 0.6), TA.MIDDLE_CENTER, 0.08)
    for x, s in ((2, "T"), (3, "TV"), (4, "")):
        for y in (arriba, abajo):
            caja(x - 0.17, y + 0.17, 0.34, 0.34)
            txt(s, (x, y), TA.MIDDLE_CENTER)
    linea((4, arriba - 0.17), (4, abajo + 0.17), grosor=50)
    linea((3.95, abajo + 0.17), (3.95, arriba - 0.17))
    linea((2, arriba + 0.17), (2, -0.6)), linea((3, arriba + 0.17), (3, -0.6))
    for y, s in ((-0.75, "LOS TUBOS SUBEN AL CIELO"), (arriba, f"T: TOMACORRIENTE. TV: DATOS Y COAXIAL. A {numero(alta, 2)} m"),
                 ((arriba + abajo) / 2, "BAJANTE PVC DE 38 mm, VACÍO, PARA ESCONDER LOS CABLES"), (abajo, f"LAS MISMAS SALIDAS ABAJO, A {numero(baja, 2)} m, PARA LOS EQUIPOS")):
        linea((4.3 if y != -0.75 else 3.2, y), (6.6, y))
        txt(s, (6.7, y))


def caja_de_paso(z: Lienzo, p: Proyecto) -> None:
    """La tierra en las cajas de paso y octogonales."""
    txt, linea, caja = _trazos(z)
    canal = con_supuestos(p.requisitos.condiciones)[0].canalizacion.valor or REVISAR
    txt("DETALLE DE TIERRA EN CAJAS DE PASO, SIN ESCALA", (0, -0.12), alto=L * 1.4)
    caja(3, -1.2, 3, 2.8, grosor=50)
    for x0, x1 in ((1.6, 3.1), (5.9, 7.4)):
        linea((x0, -1.8), (x1, -1.8)), linea((x0, -2.4), (x1, -2.4))
    for i, cual in enumerate(("fase", "neutro")):
        y = -1.95 - 0.12 * i
        linea((1.6, y), (3.7, y), (4.3, -1.5 - 0.2 * i), (4.7, -1.5 - 0.2 * i), (5.3, y), (7.4, y), color=CABLES[cual][0], grosor=50)
        z.circulo((4.5, -1.5 - 0.2 * i), 0.07, CAPA)
    verde = {"color": CABLES["tierra"][0], "grosor": 50}
    linea((1.6, -2.28), (3.7, -2.28), (4.5, -2.8), (5.3, -2.28), (7.4, -2.28), **verde)
    linea((4.5, -2.8), (3.5, -3.6), **verde)
    for q in ((4.5, -2.8), (3.5, -3.6)):
        z.circulo(q, 0.07, CAPA)
    for y, a, s in ((-1.4, 6, "CAJA METÁLICA DE USO PESADO, CON SELLO UL Y TAPA"), (-2.1, 7.4, f"TUBO {canal}, CON CONECTOR EN CADA CAJA"),
                    (-2.8, 4.6, "EMPALME DE LA TIERRA CON CONECTOR DE TORSIÓN"), (-3.6, 3.6, "LA TIERRA SE ATORNILLA A LA CAJA")):
        linea((a, y), (7.7, y))
        txt(s, (7.8, y))
    txt("LA TIERRA ES CONTINUA: AL QUITAR UN APARATO NO SE INTERRUMPE LA DE LOS DEMÁS", (0, -4.4), alto=0.08)


def aire_acondicionado(z: Lienzo, p: Proyecto) -> None:
    """Cómo se conecta la condensadora, y de ella a la evaporadora."""
    txt, linea, caja = _trazos(z)
    txt("DETALLE DE CONEXIÓN DEL AIRE ACONDICIONADO, SIN ESCALA", (0, -0.12), alto=L * 1.4)
    piso = -4.4
    linea((0, piso), (8, piso), grosor=50)
    linea((3, piso), (3, -0.7), grosor=50), linea((3.15, piso), (3.15, -0.7), grosor=50)
    txt("ADENTRO", (0, -0.7), alto=0.08), txt("AFUERA", (3.4, -0.7), alto=0.08)
    caja(1.5, -1.1, 1.5, 0.5)
    txt("EVAPORADORA", (2.25, -1.35), TA.MIDDLE_CENTER, 0.08)
    caja(4.6, piso + 0.2, 1.9, 0.2)
    caja(4.8, piso + 1.4, 1.5, 1.2, grosor=50)
    z.circulo((5.55, piso + 0.8), 0.42, CAPA)
    txt("C", (5.55, piso + 0.8), TA.MIDDLE_CENTER, L * 1.4)
    caja(3.15, -2.2, 0.45, 0.6)
    txt("D", (3.37, -2.5), TA.MIDDLE_CENTER)
    linea((0, -3.1), (2.85, -3.1), (2.85, -2.5), (3.15, -2.5), grosor=50)
    txt("DEL TABLERO", (0, -2.96), alto=0.08)
    z.arco((3.6, -2.6), (4.8, piso + 1.1), CAPA, curva=0.25)
    linea((2.7, -1.6), (2.7, -1.85), (4.3, -1.85), (4.3, piso + 0.5), (4.8, piso + 0.5), tipo="DASHED")
    for y, a, s in ((-1.85, 4.3, "CABLE Y TUBOS ENTRE LAS DOS UNIDADES, SEGÚN EL FABRICANTE"), (-2.35, 3.6, "D: DESCONECTADOR NEMA 3R, A LA VISTA Y A NO MÁS DE 1 m"),
                    (-2.75, 3.95, "TUBO FLEXIBLE METÁLICO PARA INTEMPERIE, CON SUS CONECTORES"), (piso + 0.8, 6.3, "C: CONDENSADORA. SU TIERRA SE ATORNILLA AL CHASIS"),
                    (piso + 0.1, 6.5, "PEDESTAL EXTERIOR DE CONCRETO")):
        linea((a, y), (8.1, y))
        txt(s, (8.2, y))
    txt("ANTES DE CONECTARLO SE REVISAN EL CABLE Y LA PROTECCIÓN CON LA PLACA DEL EQUIPO", (0, piso - 0.3), alto=0.08)


def gabinete_telecom(z: Lienzo, p: Proyecto) -> None:
    """Lo que va adentro del gabinete de telecomunicaciones."""
    txt, linea, caja = _trazos(z)
    c, n = cargar().por_id["criterio-telecom"].parametros, sum(d.tipo == "telecom" for d in p.dispositivos)
    televisores = sum(d.tipo == "toma-tv" for d in p.dispositivos)
    txt("DETALLE DEL GABINETE DE TELECOMUNICACIONES, SIN ESCALA", (0, -0.12), alto=L * 1.4)
    caja(1.5, -1, 3.4, 3.6, grosor=50)
    linea((3.2, -0.55), (3.2, -1), grosor=50)
    filas = (("FIBRA", f"LLEGA {c['entrada']}, TUBO {c['tubo_entrada']}"), ("RED", f"MÓDULO DE CONEXIÓN CATEGORÍA 6, PARA {n} {'SALIDA' if n == 1 else 'SALIDAS'} CON {c['red']}"),
             ("TELÉFONO", "MÓDULO DE TELEFONÍA DE 4 ENTRADAS"), ("COAXIAL", f"DIVISOR DE 1 ENTRADA Y 8 SALIDAS, PARA {televisores} {'TELEVISOR' if televisores == 1 else 'TELEVISORES'}"),
             ("120 V", "TOMACORRIENTE PARA EL MÓDEM Y EL ENRUTADOR"))
    for i, (s, dice) in enumerate(filas):
        y = -1.45 - 0.66 * i
        caja(1.8, y + 0.22, 2.8, 0.44)
        txt(s, (3.2, y), TA.MIDDLE_CENTER)
        linea((4.6, y), (5.6, y))
        txt(dice, (5.7, y))
    linea((1.5, -4.3), (1, -4.3), (1, -4.7))
    for k, m in enumerate((0.18, 0.12, 0.06)):
        linea((1 - m, -4.7 - k * 0.06), (1 + m, -4.7 - k * 0.06))
    txt(f"TIERRA {calibre(c['tierra'])}", (1.3, -4.8), alto=0.08)


def de_patron(p: Proyecto) -> list:
    """Los detalles que solo van si la instalación tiene eso."""
    tipos = {d.tipo for d in p.dispositivos}
    return [caja_de_paso, *([prevista_tv] if "toma-tv" in tipos else []), *([gabinete_telecom] if tipos & {"telecom", "caja-telecom"} else []),
            *([aire_acondicionado] if tipos & {"evaporadora", "condensadora"} else [])]
