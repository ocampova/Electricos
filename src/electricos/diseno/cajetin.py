"""El cajetín: una franja a la derecha de cada lámina. Los datos de personas vienen aparte del JSON del proyecto."""
import textwrap
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from ezdxf.enums import TextEntityAlignment as TA

from electricos.diseno.cuadros import REVISAR
from electricos.ubicacion import Ubicacion

ANCHO = 88  # mm
HORA = ZoneInfo("America/Costa_Rica")
MESES = ("ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SETIEMBRE", "OCTUBRE", "NOVIEMBRE", "DICIEMBRE")
CAPA = "cuadros"


@dataclass(frozen=True)
class Cajetin:
    u: Ubicacion
    desde: int  # láminas que llevan los otros archivos del proyecto antes que este
    total: int


def cajas(c: Cajetin) -> list[tuple[str, str]]:
    """Título y contenido, de arriba hacia abajo. Un dato del registro que falta dice REVISAR; el profesional queda en blanco para llenarlo a mano."""
    u = c.u
    lugar = ", ".join(x.strip() for x in (u.senas, u.distrito, u.canton, u.provincia) if x)
    return [("PROYECTO", u.obra or REVISAR), ("PROPIETARIO", u.propietario or REVISAR), ("CÉDULA", u.cedula or REVISAR),
            ("PLANO CATASTRADO", u.catastro or REVISAR), ("FOLIO REAL", u.finca or REVISAR), ("DIRECCIÓN", lugar or REVISAR),
            ("PROFESIONAL RESPONSABLE", u.profesional or ""), ("CARNÉ DEL CFIA", u.carne or "")]


def dibujar(hoja, texto, capa: str, c: Cajetin, x: float, abajo: float, arriba: float, titulo: str, escala: str, numero: int) -> None:
    """`texto(s, x, y, alto, capa, alineado, rojo)` escribe en la lámina."""
    def raya(y: float) -> None:
        hoja.add_line((x, y), (x + ANCHO, y), dxfattribs={"layer": capa})

    def renglones(s: str, h: float) -> list[str]:
        return textwrap.wrap(s.upper(), int((ANCHO - 8) / (h * 0.95))) or [""]
    hoja.add_line((x, abajo), (x, arriba), dxfattribs={"layer": capa, "lineweight": 50})
    y = arriba
    for nombre, valor in cajas(c):
        texto(nombre, x + 4, y - 5, 2.5, CAPA)
        filas = renglones(valor, 3.5)
        for i, s in enumerate(filas):
            texto(s, x + 4, y - 11.5 - 5.5 * i, 3.5, CAPA, rojo=valor == REVISAR)
        y -= 11.5 + 5.5 * len(filas)
        raya(y)
    texto("FIRMA", x + 4, y - 5, 2.5, CAPA)
    raya(y - 32)
    # Desde abajo: el número de lámina es lo primero que se busca al hojear.
    hoy = datetime.now(HORA)
    y = abajo
    texto("LÁMINA", x + 4, y + 33, 2.5, CAPA)
    texto(f"E{numero}", x + ANCHO / 2, y + 19, 14, CAPA, TA.MIDDLE_CENTER)
    texto(f"{numero} DE {c.total}", x + ANCHO / 2, y + 6, 4, CAPA, TA.MIDDLE_CENTER)
    for nombre, valor in (("FECHA", f"{MESES[hoy.month - 1]} {hoy.year}"), ("ESCALA", escala), ("CONTENIDO", titulo)):
        y += 38 if nombre == "FECHA" else 11.5 + 5.5 * len(filas)
        raya(y)
        filas = renglones(valor, 3.5)
        texto(nombre, x + 4, y + 6.5 + 5.5 * len(filas), 2.5, CAPA)
        for i, s in enumerate(reversed(filas)):
            texto(s, x + 4, y + 5 + 5.5 * i, 3.5, CAPA)
    raya(y + 11.5 + 5.5 * len(filas))
