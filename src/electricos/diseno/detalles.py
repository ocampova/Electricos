"""Detalles de la acometida y de la puesta a tierra. Los calibres salen del cálculo; las alturas y las varillas, de las reglas."""
import math

from ezdxf.enums import TextEntityAlignment as TA

from electricos.calc.base import con_supuestos
from electricos.calc.motor import Motor
from electricos.calc.reglas import cargar
from electricos.diseno.cuadros import REVISAR, alimentacion, calibre, numero
from electricos.diseno.lienzo import Lienzo
from electricos.modelo import Dato, Proyecto

ALTO = 6.0  # m, cada uno
CAPA = "detalles"
L = 0.1


def puesta_a_tierra(z: Lienzo, p: Proyecto) -> None:
    """Hacia abajo desde (0, 0): a la izquierda el corte, a la derecha la planta."""
    c, r = cargar().por_id["criterio-tierra"].parametros, p.resultados.tableros[p.tableros[0].id].calibre_tierra
    cable, n = calibre(r.valor if r else None), c[p.requisitos.tipo_vivienda]
    largo, separa = numero(c["largo_m"], 2), numero(c["separacion_m"], 2)

    def txt(s: str, q, alto: float = L, al: TA = TA.MIDDLE_LEFT) -> None:
        z.texto(s, q, alto, CAPA, al, color=1 if REVISAR in s else 256)

    def linea(*q, **k) -> None:
        z.linea(*q, capa=CAPA, **k)
    txt("DETALLE DE PUESTA A TIERRA, SIN ESCALA", (0, -0.12), L * 1.4)
    # Corte: tablero, cable, registro y varilla
    linea((0.3, -0.6), (1.1, -0.6), (1.1, -1.4), (0.3, -1.4), cerrar=True)
    txt("TABLERO", (0.7, -1), al=TA.MIDDLE_CENTER)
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


def bajante(p: Proyecto) -> str:
    """El tubo expuesto lleva los mismos conductores, pero es metálico."""
    metal, r = cargar().valor("acometida-aerea", "tubo_expuesto"), p.resultados.tableros[p.tableros[0].id]
    fase, neutro = (x.valor if x else None for x in (r.calibre_fase, r.calibre_neutro))
    if not fase or not neutro:
        return REVISAR
    condiciones = con_supuestos(p.requisitos.condiciones)[0].model_copy(update={"canalizacion": Dato[str](valor=metal, estado="propuesto", origen="acometida-aerea")})
    m = Motor(p.requisitos.servicio, condiciones)
    tubo, _ = m.tubo(m.acometida, [fase, fase, *([neutro] if neutro != "no lleva" else [])])
    return f"{tubo} {metal}" if tubo else REVISAR


def acometida(z: Lienzo, p: Proyecto) -> None:
    """La fachada donde llegan los cables, hacia abajo desde (0, 0)."""
    regla, tele = cargar().por_id["acometida-aerea"].parametros, cargar().por_id["criterio-telecom"].parametros
    condiciones, t = con_supuestos(p.requisitos.condiciones)[0], p.tableros[0]
    r, canal = p.resultados.tableros[t.id], condiciones.canalizacion.valor or REVISAR
    menor, mayor = regla["medidor_m"]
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
    linea((x, y(medidor) - 0.35), (x, y(medidor) - 0.6))
    linea((x, y(medidor) - 1), (x, piso - 0.4), (12, piso - 0.4), grosor=50)
    txt("CONDULETA DE LA ACOMETIDA ELÉCTRICA", (x + 0.8, y(alta) + 0.35))
    txt(f"TUBO EXPUESTO {bajante(p)}, O MAYOR SI LO PIDE LA COMPAÑÍA", (x + 0.8, y(alta) + 0.15), alto=0.08)
    txt(f"AL TABLERO {t.id}: {alimentacion(r, condiciones, True)}", (x + 0.15, piso - 0.24), alto=0.08)
    txt(f"DEJAR {regla['sobrante_cm']} cm DE CABLE FUERA", (x + 0.8, y(alta) - 0.18), alto=0.08)
    # La guía lo muestra junto al medidor. El programa pone el principal en el tablero: decide el profesional.
    linea((x - 0.25, y(medidor) - 0.6), (x + 0.25, y(medidor) - 0.6), (x + 0.25, y(medidor) - 1), (x - 0.25, y(medidor) - 1), cerrar=True)
    for i, s in enumerate(("MEDIO DE", "DESCONEXIÓN", f"EXTERIOR: {REVISAR}")):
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
