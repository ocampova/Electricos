"""Detalle de la puesta a tierra. Los calibres salen del cálculo y las varillas, del criterio de diseño."""
import math

from ezdxf.enums import TextEntityAlignment as TA

from electricos.calc.reglas import cargar
from electricos.diseno.cuadros import REVISAR, calibre, numero
from electricos.diseno.lienzo import Lienzo
from electricos.modelo import Proyecto

ALTO = 6.0  # m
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
