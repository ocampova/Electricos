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

from electricos import unidades
from electricos.calc.base import con_supuestos
from electricos.calc.reglas import cargar
from electricos.diseno.asentar import espacios
from electricos.diseno.cuadros import REVISAR, acometida, alimentacion, calibre, con_gfci, corto, especial, cortocircuito, nombres, numero, tubo
from electricos.diseno.lienzo import Lienzo
from electricos.modelo import Proyecto

ANCHO = 11.5  # m, junto a los cuadros
PASO = 0.62
L = 0.1  # alto de letra
CAPA = "unifilar"


def _v(r):
    return r.valor if r else None


def alto(p: Proyecto) -> float:
    return sum((1.9 if t.alimentado_por else 3.3) + (_filas(p, t) + 1) * PASO for t in p.tableros)


def alto_general(p: Proyecto) -> float:
    return alto(p) if p.tableros[0].id != unidades.PANEL else 3.3 + (len(_medidos(p)) + 1) * PASO


def alto_de(p: Proyecto, t) -> float:
    return 1.9 + (_filas(p, t) + 1) * PASO


def _filas(p: Proyecto, t) -> int:
    return len(espacios(p, t)) + sum(c.tablero_id == t.id for c in p.circuitos)


def _medidos(p: Proyecto) -> list:
    return [t for t in p.tableros if t.alimentado_por == unidades.PANEL]


class _Dibujo:
    def __init__(self, z: Lienzo, p: Proyecto):
        self.z, self.p, self.x, self.condiciones = z, p, 2.6, con_supuestos(p.requisitos.condiciones)[0]

    def txt(self, s: str, q, alto=L, al=TA.MIDDLE_LEFT):
        self.z.texto(s, q, alto, CAPA, al, color=1 if REVISAR in s else 256)

    def linea(self, *q, grosor=-1, **k):
        self.z.linea(*q, capa=CAPA, grosor=grosor, **k)

    def interruptor(self, q, vertical=False):
        """Dos contactos y el arco entre ellos, 0,5 m de largo."""
        z = self.z
        a, b = (q, (q[0], q[1] - 0.5)) if vertical else (q, (q[0] + 0.5, q[1]))
        c, d = ((a[0], a[1] - 0.1), (b[0], b[1] + 0.1)) if vertical else ((a[0] + 0.1, a[1]), (b[0] - 0.1, b[1]))
        self.linea(a, c), self.linea(d, b)
        z.circulo(c, 0.03, CAPA), z.circulo(d, 0.03, CAPA)
        z.arco(*((d, c) if not vertical else (c, d)), CAPA, curva=0.6)

    def acometida(self) -> None:
        """De la compañía al interruptor principal, con la unión del neutro y la tierra."""
        z, x, txt, linea, t = self.z, self.x, self.txt, self.linea, self.p.tableros[0]
        r, edificio = self.p.resultados.tableros[t.id], t.id == unidades.PANEL
        txt("DIAGRAMA UNIFILAR GENERAL" if edificio else "DIAGRAMA UNIFILAR", (0, -0.12), L * 1.4)
        txt("ACOMETIDA 120/240 V, 1 FASE, 3 HILOS", (x, -0.6), al=TA.MIDDLE_CENTER)
        if not edificio:
            return self._del_pedestal(r, t)
        linea((x, -0.75), (x, -1.1), grosor=50)
        linea((x, -1.1), (x, -1.5), grosor=50)  # los medidores van después del principal, uno por apartamento
        linea((x, -1.5), (x, -2.1), grosor=50)
        metros = t.longitud_alimentador_m.valor
        fases, neutro, tierra = (calibre(_v(getattr(r, k))) for k in ("calibre_fase", "calibre_neutro", "calibre_tierra"))
        txt(f"2 FASES {fases}, NEUTRO {neutro}, {acometida(self.condiciones)}", (x + 0.35, -1.7))
        txt(f"LONGITUD {numero(metros, 1)}{' m' if metros else ''}, TUBO {tubo(r, self.condiciones)}", (x + 0.35, -1.9))
        self.interruptor((x, -2.1), vertical=True)
        amperios = _v(r.interruptor_a)
        txt(f"PRINCIPAL 2P-{numero(amperios)}{' A' if amperios else ''}", (x + 0.35, -2.3))
        corte = _v(r.capacidad_interruptiva_a)
        txt(f"CORTOCIRCUITO DISPONIBLE {cortocircuito(self.p, corte)}", (x + 0.35, -2.5))
        linea((x, -2.6), (x, -3), grosor=50)
        # Neutro y tierra se unen en el principal y van al electrodo
        linea((x, -1.95), (x - 1.8, -1.95), (x - 1.8, -2.5))
        for k, m in enumerate((0.18, 0.12, 0.06)):
            linea((x - 1.8 - m, -2.5 - k * 0.06), (x - 1.8 + m, -2.5 - k * 0.06))
        txt(f"TIERRA {tierra}", (x - 1.8, -2.8), al=TA.MIDDLE_CENTER)

    def _malla(self, q, dice: str) -> None:
        for k, m in enumerate((0.18, 0.12, 0.06)):
            self.linea((q[0] - m, q[1] - k * 0.06), (q[0] + m, q[1] - k * 0.06))
        self.txt(dice, (q[0], q[1] - 0.28), 0.08, TA.MIDDLE_CENTER)

    def _del_pedestal(self, r, t) -> None:
        """En una casa el medidor y el principal van juntos en el pedestal. De ahí al tablero salen fases, neutro y tierra."""
        z, x, txt, linea, c = self.z, self.x, self.txt, self.linea, cargar().por_id["criterio-tierra"].parametros
        tierra, amperios, metros = calibre(_v(r.calibre_tierra)), _v(r.interruptor_a), t.longitud_alimentador_m.valor
        linea((x, -0.7), (x, -0.85), grosor=50)
        z.circulo((x, -1.05), 0.2, CAPA)
        txt("M", (x, -1.05), L * 1.4, TA.MIDDLE_CENTER)
        txt("MEDIDOR", (x - 0.3, -1.05), al=TA.MIDDLE_RIGHT)
        linea((x, -1.25), (x, -1.4), grosor=50)
        self.interruptor((x, -1.4), vertical=True)
        linea((x, -1.9), (x, -3), grosor=50)
        linea((x - 1.25, -0.78), (x + 7, -0.78), (x + 7, -1.95), (x - 1.25, -1.95), cerrar=True, tipo="DASHED")
        txt("PEDESTAL DE CONCRETO", (x + 6.9, -0.9), 0.08, TA.MIDDLE_RIGHT)
        txt(f"PRINCIPAL 2P-{numero(amperios)}{' A' if amperios else ''}, NEMA 3R", (x + 0.35, -1.45))
        txt(f"CORTOCIRCUITO DISPONIBLE {cortocircuito(self.p, _v(r.capacidad_interruptiva_a))}", (x + 0.35, -1.62), 0.08)
        txt("EL NEUTRO SE UNE CON LA TIERRA SOLO AQUÍ", (x + 0.35, -1.78), 0.08)
        linea((x, -1.4), (x - 1.8, -1.4), (x - 1.8, -2.1))
        self._malla((x - 1.8, -2.1), f"TIERRA {tierra}, {c['pedestal']} VARILLA")
        serie = f" ({cargar().valor('criterio-acometida', 'serie')})" if self.condiciones.material_acometida.valor == "aluminio" else ""
        txt(alimentacion(r, self.condiciones, True) + serie, (x + 0.35, -2.2))
        txt(f"SUBTERRÁNEA, LONGITUD {numero(metros, 1)}{' m' if metros else ''}", (x + 0.35, -2.4))
        # La malla del tablero
        linea((x - 1.3, -2.8), (x - 1.8, -2.8), (x - 1.8, -2.95))
        self._malla((x - 1.8, -2.95), f"TIERRA {tierra},")
        txt(f"{c['casa']} VARILLAS", (x - 1.8, -3.36), 0.08, TA.MIDDLE_CENTER)

    def barras_de(self, titulo: str, filas: int, arriba: float) -> tuple[dict, float]:
        """El recuadro de un tablero con sus barras."""
        x, linea = self.x, self.linea
        abajo = arriba - 0.2 - (filas + 1) * PASO
        linea((x - 1.3, arriba + 0.2), (ANCHO, arriba + 0.2), (ANCHO, abajo), (x - 1.3, abajo), cerrar=True, tipo="DASHED")
        self.txt(titulo, (ANCHO - 0.1, arriba + 0.05), al=TA.MIDDLE_RIGHT)
        barras = {"A": x - 0.12, "B": x + 0.12}
        linea((barras["A"], arriba), (barras["B"], arriba), grosor=50)
        for f, bx in barras.items():
            linea((bx, arriba), (bx, abajo + 0.3), grosor=70)
            self.txt(f, (bx, abajo + 0.17), al=TA.MIDDLE_CENTER)
        return barras, abajo

    def supresor(self, barras: dict, arriba: float) -> None:
        x, linea, y = self.x, self.linea, arriba - 0.35
        linea((barras["A"], y), (x - 0.6, y))
        linea((x - 1.1, y - 0.12), (x - 0.6, y - 0.12), (x - 0.6, y + 0.12), (x - 1.1, y + 0.12), cerrar=True)
        self.txt("SPD", (x - 0.85, y), al=TA.MIDDLE_CENTER)
        s = cargar().valor("criterio-espacios", "supresor")
        self.txt(f"2P-{s['interruptor_a']} A, {calibre(s['calibre'])}", (x - 1.2, y - 0.24), 0.08)
        self.txt(f"TIPO {s['tipo']}, {s['ka']} kA", (x - 1.2, y - 0.38), 0.08)

    def salida(self, barras: dict, y: float, fases, proteccion: str, nombre: str, detalle: str, medidor: bool = False) -> None:
        z, x, linea = self.z, self.x, self.linea
        for f in fases:
            z.circulo((barras[f], y), 0.03, CAPA)
        if medidor:
            linea((barras[fases[0]], y), (x + 0.3, y)), linea((x + 0.6, y), (x + 0.7, y))
            z.circulo((x + 0.45, y), 0.15, CAPA)
            self.txt("M", (x + 0.45, y), al=TA.MIDDLE_CENTER)
        a = x + (0.7 if medidor else 0.4)
        if not medidor:
            linea((barras[fases[0]], y), (a, y))
        self.interruptor((a, y))
        linea((a + 0.5, y), (x + 2.6, y))
        self.txt(proteccion, (a + 0.6, y + 0.11))
        self.txt(nombre, (x + 2.75, y + 0.09))
        self.txt(detalle, (x + 2.75, y - 0.09), 0.08)

    @staticmethod
    def conductores(r, fases) -> str:
        neutro = calibre(_v(r.calibre_neutro))
        return (f"{len(fases)} FASE{'S' if len(fases) > 1 else ''} {calibre(_v(r.calibre_fase))}, "
                f"{neutro if neutro == 'SIN NEUTRO' else 'NEUTRO ' + neutro}, TIERRA {calibre(_v(r.calibre_tierra))}")

    def alimentador(self, id_: str) -> tuple[str, str]:
        q, m = self.p.resultados.tableros[id_], next(h for h in self.p.tableros if h.id == id_).longitud_alimentador_m.valor
        a = _v(q.interruptor_a)
        return f"2P-{numero(a)}{' A' if a else ''}", f"{self.conductores(q, 'AB')}, LONGITUD {numero(m, 1)}{' m' if m else ''}, TUBO {tubo(q, self.condiciones)}"

    def salidas(self, t, barras: dict, arriba: float, tipico: bool = False) -> None:
        p, nombre = self.p, corto if tipico else unidades.rotulo
        lineas, gfci = [], con_gfci(p)
        for id_ in espacios(p, t):
            proteccion, detalle = self.alimentador(id_)
            lineas.append(("AB", proteccion, f"{nombre(id_)}  TABLERO {nombre(id_)}", detalle))
        for c in sorted((c for c in p.circuitos if c.tablero_id == t.id), key=lambda c: c.posiciones):
            q = p.resultados.circuitos[c.id]
            a = _v(q.interruptor_a)
            carga = "" if c.uso == "bano" and not c.carga_w.valor else "PREVISTA, " if c.uso == "prevista" else f"{numero(c.carga_w.valor)} W, "
            lineas.append((c.fases, f"{len(c.fases)}P-{numero(a)}{' A' if a else ''}{(' ' + especial(p, c, gfci)).rstrip()}",
                           f"{nombre(c.id)}  {c.descripcion.upper()}", f"{carga}{self.conductores(q, c.fases)}, TUBO {tubo(q, self.condiciones)}"))
        for k, x in enumerate(lineas):
            self.salida(barras, arriba - 0.35 - (k + 0.5) * PASO, *x)


def dibujar(z: Lienzo, p: Proyecto) -> None:
    """Hacia abajo desde (0, 0). Todo sale de los resultados guardados; lo que falta dice REVISAR."""
    d, arriba = _Dibujo(z, p), -3
    d.acometida()
    for t in p.tableros:
        if t.alimentado_por:
            arriba = abajo - 1.7
            _llega(d, arriba, f"VIENE DEL TABLERO {unidades.rotulo(t.alimentado_por)}")
        barras, abajo = d.barras_de(f"TABLERO {unidades.rotulo(t.id)}", _filas(p, t), arriba)
        if _v(p.resultados.tableros[t.id].supresor_sobretensiones):
            d.supresor(barras, arriba)
        d.salidas(t, barras, arriba)


def _llega(d: _Dibujo, arriba: float, texto: str) -> None:
    d.linea((d.x, arriba + 0.6), (d.x, arriba), grosor=50)
    d.txt(texto, (d.x, arriba + 0.72), al=TA.MIDDLE_CENTER)


def dibujar_general(z: Lienzo, p: Proyecto) -> None:
    """El de un edificio: de la acometida al medidor y al cable de cada tablero."""
    if p.tableros[0].id != unidades.PANEL:
        return dibujar(z, p)
    d, arriba, medidos = _Dibujo(z, p), -3, _medidos(p)
    d.acometida()
    barras, _ = d.barras_de(f"{unidades.PANEL}, PANEL DE MEDIDORES", len(medidos), arriba)
    for k, t in enumerate(medidos):
        proteccion, detalle = d.alimentador(t.id)
        d.salida(barras, arriba - 0.35 - (k + 0.5) * PASO, "AB", proteccion, f"{t.id}  {unidades.nombre(unidades.de_tablero(t.id)).upper()}", detalle, medidor=True)


def dibujar_tablero(z: Lienzo, p: Proyecto, g: list) -> None:
    """El de unos tableros iguales de un edificio."""
    d, t, arriba = _Dibujo(z, p), g[0], -1.4
    d.txt(f"DIAGRAMA UNIFILAR DE {nombres([x.id for x in g])}", (0, -0.12), L * 1.4)
    _llega(d, arriba, "VIENE DEL PANEL DE MEDIDORES" if t.alimentado_por == unidades.PANEL else f"VIENE DEL TABLERO {corto(t.alimentado_por) if len(g) > 1 else unidades.rotulo(t.alimentado_por)}")
    barras, _ = d.barras_de(f"TABLERO{'S' if len(g) > 1 else ''} {nombres([x.id for x in g])}", _filas(p, t), arriba)
    if _v(p.resultados.tableros[t.id].supresor_sobretensiones):
        d.supresor(barras, arriba)
    d.salidas(t, barras, arriba, len(g) > 1)
