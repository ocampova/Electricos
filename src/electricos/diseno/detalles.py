"""Detalles de la acometida, de la zanja y de la puesta a tierra. Los calibres salen del cálculo; las alturas y las varillas, de las reglas."""
import math

from ezdxf.enums import TextEntityAlignment as TA

from electricos import unidades
from electricos.calc.base import con_supuestos
from electricos.calc.motor import Motor
from electricos.calc.reglas import cargar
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


def acometida(z: Lienzo, p: Proyecto) -> None:
    """La fachada donde llegan los cables, hacia abajo desde (0, 0)."""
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
CABLES = {"fase": (1, "FASE: ROJO, NEGRO O AZUL"), "retorno": (30, "RETORNO: OTRO COLOR DE FASE"), "neutro": (8, "NEUTRO: BLANCO"), "tierra": (3, "TIERRA: VERDE")}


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
    _conexion(z, p, "DETALLE DE CONEXIÓN DE APAGADORES, SIN ESCALA", "APAGADOR", {"fase": ((4.9, -2.5), "LLEGA LA FASE"), "retorno": ((4.9, -3.3), "SALE EL RETORNO A LA LUZ")})


def conexion_toma(z: Lienzo, p: Proyecto) -> None:
    _conexion(z, p, "DETALLE DE CONEXIÓN DE TOMACORRIENTES, SIN ESCALA", "TOMA", {"fase": ((4.9, -2.7), "FASE AL BORNE DORADO"), "neutro": ((4.1, -2.7), "NEUTRO AL BORNE PLATEADO")})
