"""Diagrama unifilar: acometida, medidor, principal, tierra, supresor y circuitos.

Adaptado de skills/diagrama-unifilar/scripts/generar.py de
https://github.com/santmun/autocad-claude-skills, sin sus cálculos ni tablas.
Aviso de licencia del original:

MIT License

Copyright (c) 2026 Santiago

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
from ezdxf.enums import TextEntityAlignment as TA

from electricos.calc.base import con_supuestos
from electricos.diseno.cuadros import REVISAR, acometida, calibre, numero
from electricos.diseno.lienzo import Lienzo
from electricos.modelo import Proyecto

ANCHO = 11.5  # m, junto a los cuadros
PASO = 0.62
L = 0.1  # alto de letra
CAPA = "unifilar"


def _v(r):
    return r.valor if r else None


def alto(p: Proyecto) -> float:
    return 3.3 + (len(p.circuitos) + 1) * PASO


def dibujar(z: Lienzo, p: Proyecto) -> None:
    """Hacia abajo desde (0, 0). Todo sale de los resultados guardados; lo que falta dice REVISAR."""
    [t] = p.tableros
    r, x = p.resultados.tableros[t.id], 2.6

    def txt(s: str, q, alto=L, al=TA.MIDDLE_LEFT):
        z.texto(s, q, alto, CAPA, al, color=1 if REVISAR in s else 256)

    def linea(*q, grosor=-1, **k):
        z.linea(*q, capa=CAPA, grosor=grosor, **k)

    def interruptor(q, vertical=False):
        """Dos contactos y el arco entre ellos, 0,5 m de largo."""
        a, b = (q, (q[0], q[1] - 0.5)) if vertical else (q, (q[0] + 0.5, q[1]))
        c, d = ((a[0], a[1] - 0.1), (b[0], b[1] + 0.1)) if vertical else ((a[0] + 0.1, a[1]), (b[0] - 0.1, b[1]))
        linea(a, c), linea(d, b)
        z.circulo(c, 0.03, CAPA), z.circulo(d, 0.03, CAPA)
        z.arco(*((d, c) if not vertical else (c, d)), CAPA, curva=0.6)

    txt("DIAGRAMA UNIFILAR", (0, -0.12), L * 1.4)
    txt("ACOMETIDA 120/240 V, 1 FASE, 3 HILOS", (x, -0.6), al=TA.MIDDLE_CENTER)
    linea((x, -0.75), (x, -1.1), grosor=50)
    z.circulo((x, -1.3), 0.2, CAPA)
    txt("M", (x, -1.3), L * 1.4, TA.MIDDLE_CENTER)
    txt("MEDIDOR", (x - 0.35, -1.3), al=TA.MIDDLE_RIGHT)
    linea((x, -1.5), (x, -2.1), grosor=50)
    metros = t.longitud_alimentador_m.valor
    fases, neutro, tierra = (calibre(_v(getattr(r, k))) for k in ("calibre_fase", "calibre_neutro", "calibre_tierra"))
    txt(f"2 FASES {fases}, NEUTRO {neutro}, {acometida(con_supuestos(p.requisitos.condiciones)[0])}", (x + 0.35, -1.7))
    txt(f"LONGITUD {numero(metros, 1)}{' m' if metros else ''}, TUBO {REVISAR}", (x + 0.35, -1.9))
    interruptor((x, -2.1), vertical=True)
    amperios = _v(r.interruptor_a)
    txt(f"PRINCIPAL 2P-{numero(amperios)}{' A' if amperios else ''}", (x + 0.35, -2.3))
    corte = _v(r.capacidad_interruptiva_a)
    txt(f"CORTOCIRCUITO DISPONIBLE {numero(corte)}{' A' if corte else ''}", (x + 0.35, -2.5))
    linea((x, -2.6), (x, -3), grosor=50)

    # Barras del tablero
    n = len(p.circuitos)
    arriba, abajo = -3, -3.2 - (n + 1) * PASO
    linea((x - 1.3, arriba + 0.2), (ANCHO, arriba + 0.2), (ANCHO, abajo), (x - 1.3, abajo), cerrar=True, tipo="DASHED")
    txt(f"TABLERO {t.id}", (ANCHO - 0.1, arriba + 0.05), al=TA.MIDDLE_RIGHT)
    barras = {"A": x - 0.12, "B": x + 0.12}
    linea((barras["A"], arriba), (barras["B"], arriba), grosor=50)
    for f, bx in barras.items():
        linea((bx, arriba), (bx, abajo + 0.3), grosor=70)
        txt(f, (bx, abajo + 0.17), al=TA.MIDDLE_CENTER)
    # Neutro y tierra se unen en el principal y van al electrodo
    linea((x, -1.95), (x - 1.8, -1.95), (x - 1.8, -2.5))
    for k, m in enumerate((0.18, 0.12, 0.06)):
        linea((x - 1.8 - m, -2.5 - k * 0.06), (x - 1.8 + m, -2.5 - k * 0.06))
    txt(f"TIERRA {tierra}", (x - 1.8, -2.8), al=TA.MIDDLE_CENTER)
    if _v(r.supresor_sobretensiones):
        y = arriba - 0.35
        linea((barras["A"], y), (x - 0.6, y))
        linea((x - 1.1, y - 0.12), (x - 0.6, y - 0.12), (x - 0.6, y + 0.12), (x - 1.1, y + 0.12), cerrar=True)
        txt("SPD", (x - 0.85, y), al=TA.MIDDLE_CENTER)

    for k, c in enumerate(sorted(p.circuitos, key=lambda c: c.posiciones)):
        q, y = p.resultados.circuitos[c.id], arriba - 0.35 - (k + 0.5) * PASO
        for f in c.fases:
            z.circulo((barras[f], y), 0.03, CAPA)
        linea((barras[c.fases[0]], y), (x + 0.4, y))
        interruptor((x + 0.4, y))
        linea((x + 0.9, y), (x + 2.6, y))
        a = _v(q.interruptor_a)
        txt(f"{len(c.fases)}P-{numero(a)}{' A' if a else ''}{' AFCI' if _v(q.falla_arco) else ''}", (x + 1, y + 0.11))
        neutro = calibre(_v(q.calibre_neutro))
        txt(f"{c.id}  {c.descripcion.upper()}", (x + 2.75, y + 0.09))
        carga = "" if c.uso == "bano" else f"{numero(c.carga_w.valor)} W, "
        txt(f"{carga}{len(c.fases)} FASE{'S' if len(c.fases) > 1 else ''} {calibre(_v(q.calibre_fase))}, "
            f"{neutro if neutro == 'SIN NEUTRO' else 'NEUTRO ' + neutro}, TIERRA {calibre(_v(q.calibre_tierra))}, TUBO {_v(q.tubo) or REVISAR}", (x + 2.75, y - 0.09), 0.08)
