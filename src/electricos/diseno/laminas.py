"""Láminas para imprimir: iluminación, tomacorrientes y cuadros. Cada una es una vista de una parte del modelo."""
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ezdxf.document import Drawing
from ezdxf.enums import TextEntityAlignment as TA

from electricos.diseno import cajetin
from electricos.diseno.cajetin import Cajetin
from electricos.diseno.lienzo import _libre, al_archivo
from electricos.extract.control import MARCA
from electricos.modelo import Nivel, Proyecto

PAPEL = (841, 594)  # mm: A1
MARGEN = 15
CABEZA = 28  # mm arriba para el título
ESCALAS = (50, 75, 100, 125, 150, 200, 250, 500)
OCULTAS = {"ILUMINACIÓN": ("tomas", "equipos", "telecom", "detectores", "circuitos-tomas", "textos-tomas"),
           "TOMACORRIENTES": ("luces", "apagadores", "circuitos-luces", "textos-luces")}


@dataclass(frozen=True)
class Zona:
    """Un rectángulo del modelo en unidades del archivo; `f` son los metros por unidad."""
    x0: float
    y0: float
    x1: float
    y1: float
    f: float

    def corrida(self, dx: float) -> "Zona":
        return replace(self, x0=self.x0 + dx, x1=self.x1 + dx)

    def en_papel(self, escala: int) -> tuple[float, float]:
        return (self.x1 - self.x0) * self.f * 1000 / escala, (self.y1 - self.y0) * self.f * 1000 / escala


def de_planta(p: Proyecto, n: Nivel) -> Zona:
    """Los cuartos, los dispositivos y un margen donde suelen ir los ejes y las cotas."""
    t, f = al_archivo(n), n.metros_por_unidad.valor
    puntos = [t(q) for r in p.recintos if r.nivel_id == n.id for q in r.poligono] + [t(d.posicion) for d in p.dispositivos if d.nivel_id == n.id]
    xs, ys = zip(*(puntos or [t((0, 0))]))
    return Zona(min(xs) - 2 / f, min(ys) - 2 / f, max(xs) + 2 / f, max(ys) + 2 / f, f)


def titulo_de(n: Nivel, cual: str) -> str:
    return f"PLANTA DE DISTRIBUCIÓN ELÉCTRICA, {n.nombre.upper()} ({cual})"


def agregar_laminas(doc: Drawing, p: Proyecto, niveles: list[Nivel], capas: dict[str, str], estilo: str, datos: Cajetin, plantas: dict[tuple[str, str], Zona],
                    resumen: Zona | None = None,
                    propias: Sequence[tuple[str, Zona, bool]] = ()) -> None:
    """`plantas` dice dónde está cada una, por nivel y título. `propias` son las que no son de una planta: título, zona y si llevan su escala dentro."""
    if doc.dxfversion <= "AC1009":  # el formato R12 no admite varias láminas
        return
    ventanas = _libre(doc.layers.has_entry, "E-VENTANAS")
    doc.layers.add(ventanas, color=8).dxf.plot = 0
    numero = datos.desde

    def lamina(titulo: str, zona: Zona, ocultas: tuple[str, ...] = (), al_lado: Zona | None = None, indicada: bool = False, dice_arriba: str = "") -> None:
        nonlocal numero
        numero += 1
        ancho, alto = PAPEL[0] - 2 * MARGEN - cajetin.ANCHO, PAPEL[1] - 2 * MARGEN - CABEZA
        libre = ancho - (al_lado.en_papel(50)[0] + 10 if al_lado else 0)
        escala = next((e for e in ESCALAS if (m := zona.en_papel(e))[0] <= libre and m[1] <= alto), ESCALAS[-1])
        base = re.sub(r'[<>/\\":;?*|=`,]', " ", f"E{numero} {titulo}")[:60].strip()
        hoja = doc.layouts.new(_libre(lambda s: s.casefold() in {x.casefold() for x in doc.layouts.names()}, base))
        hoja.page_setup(size=PAPEL, margins=(0, 0, 0, 0), units="mm")
        hoja.add_lwpolyline([(MARGEN, MARGEN), (PAPEL[0] - MARGEN, MARGEN), (PAPEL[0] - MARGEN, PAPEL[1] - MARGEN), (MARGEN, PAPEL[1] - MARGEN)],
                            close=True, dxfattribs={"layer": capas["cuadros"], "lineweight": 50})
        arriba, derecha = PAPEL[1] - MARGEN, PAPEL[0] - MARGEN - cajetin.ANCHO
        dice = "INDICADA" if indicada else f"1:{escala}"

        def texto(s: str, x: float, y: float, h: float, capa: str, al: TA = TA.MIDDLE_LEFT, rojo: bool = False) -> None:
            hoja.add_text(s, height=h, dxfattribs={"layer": capas[capa], "style": estilo, "color": 1 if rojo else 256}).set_placement((x, y), align=al)
        texto(f"E{numero}  {dice_arriba or titulo}", MARGEN + 6, arriba - 9, 6, "cuadros")
        texto(f"ESCALA {dice}", MARGEN + 6, arriba - 19, 4, "cuadros")
        texto(MARCA, derecha - 6, arriba - 9, 6, "borrador", TA.MIDDLE_RIGHT)
        cajetin.dibujar(hoja, texto, capas["cuadros"], datos, derecha, MARGEN, arriba, titulo, dice, numero)

        def ventana(z: Zona, e: int, x: float, y: float, sin: tuple[str, ...] = ()) -> None:
            w, h = z.en_papel(e)
            v = hoja.add_viewport((x, y), (w, h), ((z.x0 + z.x1) / 2, (z.y0 + z.y1) / 2), z.y1 - z.y0, dxfattribs={"layer": ventanas})
            v.frozen_layers = [capas[c] for c in sin]
        w, h = zona.en_papel(escala)
        ventana(zona, escala, MARGEN + libre / 2, MARGEN + alto / 2 if h < alto else MARGEN + h / 2, ocultas)
        if al_lado:  # el reglamento pide el resumen arriba a la derecha de la primera lámina
            w, h = al_lado.en_papel(50)
            ventana(al_lado, 50, derecha - 5 - w / 2, arriba - CABEZA - h / 2)

    for i, n in enumerate(niveles):
        for titulo, ocultas in OCULTAS.items():
            nombre = f"{titulo}{f' {n.nombre.upper()}' if len(p.niveles) > 1 else ''}"
            lamina(nombre, plantas[n.id, titulo], ocultas, resumen if i == 0 and numero == datos.desde else None,
                   dice_arriba=titulo_de(n, titulo))
    for titulo, zona, indicada in propias:
        lamina(titulo, zona, indicada=indicada)
