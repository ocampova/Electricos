"""Dibujo del diagrama unifilar y su cuadro de circuitos en DXF.

Solo dibuja: no calcula ni decide nada. Todo dato que falte sale como "REVISAR".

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
import ezdxf
from ezdxf.document import Drawing
from ezdxf.enums import TextEntityAlignment as TA

from electricos_proto.reglas import REVISAR, evaluar

H = 2.5  # altura base del texto
CAPAS = {"E-BUS": 1, "E-CIRCUITOS": 4, "E-SIMBOLOS": 2, "E-TIERRA": 3, "E-TEXTOS": 7, "E-TABLA": 3,
         "E-MARCO": 7, "E-REVISAR": 1}
PASO = 11  # separación vertical entre circuitos
COLUMNAS = [("CIRC.", 10), ("DESCRIPCIÓN", 40), ("W", 12), ("V", 9), ("FASES", 11), ("PROT.", 17), ("L (m)", 11),
            ("FASE AWG", 17), ("NEUTRO AWG", 19), ("TIERRA AWG", 19), ("TUBO", 14), ("GFCI", 14), ("AFCI", 14)]


def _v(valor, formato="{}") -> str:
    return REVISAR.upper() if valor in (None, REVISAR) else formato.format(valor)


def _proteccion(polos, amperios) -> str:
    return f"{polos}P-{_v(amperios, '{} A')}"


def _neutro(c: dict) -> str:
    """Un circuito de 240 V puede llevar neutro o no: si no se indica, hay que revisarlo."""
    if c.get("con_neutro") is None:
        return _v(None)
    return _v(c.get("calibre_neutro")) if c["con_neutro"] else "SIN NEUTRO"


def dibujar(proyecto: dict) -> Drawing:
    """Dibuja el proyecto y devuelve el documento; se guarda con `doc.saveas(ruta)`.

    proyecto: titulo, servicio, principal {amperios, calibre_fase, calibre_neutro, calibre_tierra}, circuitos.
    circuito: id, descripcion, watts, volts, fases (["A"], ["B"] o ["A", "B"]), con_neutro, longitud_m,
              amperios, calibre_fase, calibre_neutro, calibre_tierra, tubo.
    """
    circuitos = proyecto["circuitos"]
    if not circuitos:
        raise ValueError("El proyecto no tiene circuitos")
    for c in circuitos:
        if c["fases"] not in (["A"], ["B"], ["A", "B"]):
            raise ValueError(f"Fases no válidas en {c['id']}: {c['fases']}")

    doc = ezdxf.new("R2018", setup=True)
    doc.units = ezdxf.units.MM
    msp = doc.modelspace()
    for nombre, color in CAPAS.items():
        doc.layers.add(nombre, color=color)
    doc.styles.add("ELEC", font="arial.ttf")

    def txt(s, p, alto=H, al=TA.MIDDLE_LEFT, capa="E-TEXTOS"):
        if REVISAR.upper() in s:
            capa = "E-REVISAR"
        msp.add_text(s, height=alto, dxfattribs={"layer": capa, "style": "ELEC"}).set_placement(p, align=al)

    def linea(a, b, capa="E-CIRCUITOS", grosor=25):
        msp.add_line(a, b, dxfattribs={"layer": capa, "lineweight": grosor})

    def nodo(x, y):
        msp.add_circle((x, y), 0.6, dxfattribs={"layer": "E-BUS"})

    def interruptor(x, y, rotulo):
        simbolo = {"layer": "E-SIMBOLOS"}
        linea((x, y), (x + 4, y))
        msp.add_circle((x + 4.6, y), 0.6, dxfattribs=simbolo)
        msp.add_arc((x + 7, y), 2.4, 20, 160, dxfattribs=simbolo)
        msp.add_circle((x + 9.4, y), 0.6, dxfattribs=simbolo)
        linea((x + 10, y), (x + 14, y))
        txt(rotulo, (x + 7, y + 3.2), H * 0.65, TA.BOTTOM_CENTER)

    # Acometida, medidor, principal y puesta a tierra
    bx = 40
    principal = proyecto.get("principal", {})
    txt(f"ACOMETIDA {_v(proyecto.get('servicio'))}", (bx, 22), H, TA.MIDDLE_CENTER)
    linea((bx, 19), (bx, 14), "E-BUS", 50)
    msp.add_circle((bx, 10), 4, dxfattribs={"layer": "E-SIMBOLOS"})
    txt("M", (bx, 10), H * 1.3, TA.MIDDLE_CENTER)
    txt("MEDIDOR", (bx + 6, 10), H * 0.8)
    linea((bx, 6), (bx, 2), "E-BUS", 50)
    msp.add_arc((bx, -1), 3, 110, 250, dxfattribs={"layer": "E-SIMBOLOS"})
    linea((bx, -4), (bx, -9), "E-BUS", 50)
    txt(f"PRINCIPAL {_proteccion(2, principal.get('amperios'))}", (bx + 5, 1), H * 0.8)
    txt(f"FASES {_v(principal.get('calibre_fase'))} · NEUTRO {_v(principal.get('calibre_neutro'))} · "
        f"TIERRA {_v(principal.get('calibre_tierra'))} AWG", (bx + 5, -2.5), H * 0.65)
    supresor = evaluar("supresor_sobretensiones", proyecto)
    txt(f"SUPRESOR DE SOBRETENSIONES: {supresor.upper()}", (bx + 5, -5.5), H * 0.65)
    linea((bx - 4, 10), (bx - 24, 10), "E-TIERRA")
    linea((bx - 24, 10), (bx - 24, 4), "E-TIERRA")
    for k, ancho in enumerate((3, 2, 1)):
        linea((bx - 24 - ancho, 4 - k * 0.9), (bx - 24 + ancho, 4 - k * 0.9), "E-TIERRA", 35)
    txt("PUESTA A TIERRA", (bx - 24, 0.5), H * 0.6, TA.TOP_CENTER)

    # Tablero
    yb0, yb1 = -14, -14 - len(circuitos) * PASO
    msp.add_lwpolyline([(bx - 8, yb0 + 5), (bx + 122, yb0 + 5), (bx + 122, yb1 - 2), (bx - 8, yb1 - 2)], close=True,
                       dxfattribs={"layer": "E-MARCO", "linetype": "DASHED"})
    linea((bx, -9), (bx, yb0 + 3.5), "E-BUS", 50)
    linea((bx - 2, yb0 + 3.5), (bx + 2, yb0 + 3.5), "E-BUS", 50)
    barras = {"A": bx - 2, "B": bx + 2}
    for fase, x in barras.items():
        linea((x, yb0 + 3.5), (x, yb1), "E-BUS", 70)
        txt(fase, (x, yb1 - 4.5), H * 0.7, TA.MIDDLE_CENTER)
    linea((bx - 5.5, yb0), (bx - 5.5, yb1), "E-TIERRA", 50)
    txt("T", (bx - 5.5, yb1 - 4.5), H * 0.7, TA.MIDDLE_CENTER, "E-TIERRA")

    filas = []
    for k, c in enumerate(circuitos):
        y = yb0 - 6 - k * PASO
        for fase in c["fases"]:
            nodo(barras[fase], y)
        linea((barras[c["fases"][0]], y), (bx + 4, y))
        prot = _proteccion(len(c["fases"]), c.get("amperios"))
        gfci, afci = evaluar("gfci", c).upper(), evaluar("afci", c).upper()
        neutro = _neutro(c)
        rotulo_neutro = neutro if c.get("con_neutro") is False else f"NEUTRO {neutro}"
        interruptor(bx + 4, y, prot)
        txt(f"{c['id']}  {c['descripcion']} · {c['watts']:g} W · {c['volts']} V", (bx + 21, y + 1.6), H * 0.75)
        txt(f"FASE {_v(c.get('calibre_fase'))} · {rotulo_neutro} · TIERRA {_v(c.get('calibre_tierra'))} · "
            f"TUBO {_v(c.get('tubo'))}", (bx + 21, y - 1.6), H * 0.6)
        filas.append([c["id"], c["descripcion"], f"{c['watts']:g}", str(c["volts"]), "-".join(c["fases"]), prot,
                      _v(c.get("longitud_m"), "{:g}"), _v(c.get("calibre_fase")), neutro,
                      _v(c.get("calibre_tierra")), _v(c.get("tubo")), gfci, afci])

    # Cuadro de circuitos
    x0, y0, alto = bx + 134, 10, 5.0
    ancho_total = sum(a for _, a in COLUMNAS)
    txt(proyecto.get("titulo", "DIAGRAMA UNIFILAR"), (x0, y0 + 12), H * 1.25)
    txt("PRELIMINAR: REQUIERE REVISIÓN DE UN INGENIERO", (x0, y0 + 5), H * 0.8, capa="E-REVISAR")
    y_fin = y0 - (len(filas) + 1) * alto
    for k in range(len(filas) + 2):
        linea((x0, y0 - k * alto), (x0 + ancho_total, y0 - k * alto), "E-TABLA")
    x = x0
    for col, (nombre, ancho) in enumerate(COLUMNAS):
        linea((x, y0), (x, y_fin), "E-TABLA")
        txt(nombre, (x + ancho / 2, y0 - alto / 2), H * 0.6, TA.MIDDLE_CENTER, "E-TABLA")
        for f, fila in enumerate(filas):
            yf = y0 - alto * (f + 1.5)
            if nombre == "DESCRIPCIÓN":
                txt(fila[col], (x + 1, yf), H * 0.6)
            else:
                txt(fila[col], (x + ancho / 2, yf), H * 0.6, TA.MIDDLE_CENTER)
        x += ancho
    linea((x, y0), (x, y_fin), "E-TABLA")

    fx0, fx1, fy0, fy1 = bx - 42, x + 8, min(yb1 - 12, y_fin - 8), y0 + 20
    msp.add_lwpolyline([(fx0, fy0), (fx1, fy0), (fx1, fy1), (fx0, fy1)], close=True,
                       dxfattribs={"layer": "E-MARCO", "lineweight": 70})
    doc.set_modelspace_vport(height=(fy1 - fy0) * 1.05, center=((fx0 + fx1) / 2, (fy0 + fy1) / 2))
    return doc
