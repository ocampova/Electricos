"""DXF de control: el plano original con los recintos reconocidos en capas nuevas, para comprobarlos en AutoCAD."""
import math
from pathlib import Path

from ezdxf.document import Drawing
from shapely import Polygon

from electricos.ingest.lectura import abrir
from electricos.modelo import Proyecto

MARCA = "BORRADOR - REQUIERE REVISIÓN PROFESIONAL"
CAPAS = {"RECINTOS": 3, "ABERTURAS": 4, "MUEBLES": 6, "BORRADOR": 1}


def agregar_control(doc: Drawing, p: Proyecto, archivo_id: str) -> None:
    """Solo agrega capas y entidades: lo que ya estaba no se toca."""
    capas = {}
    for nombre, color in CAPAS.items():
        capa = f"E-CTRL-{nombre}"
        while doc.layers.has_entry(capa):  # el archivo podría ser un control anterior
            capa += "_"
        doc.layers.add(capa, color=color)
        capas[nombre] = {"layer": capa}
    msp = doc.modelspace()
    for n in (n for n in p.niveles if n.archivo_id == archivo_id and n.metros_por_unidad.valor):
        f = n.metros_por_unidad.valor
        giro = math.radians(n.rotacion_grados)

        def al_archivo(q, n=n, f=f, giro=giro) -> tuple[float, float]:
            x, y = q[0] / f, q[1] / f
            return (n.origen_archivo[0] + x * math.cos(giro) - y * math.sin(giro),
                    n.origen_archivo[1] + x * math.sin(giro) + y * math.cos(giro))

        for r in (r for r in p.recintos if r.nivel_id == n.id):
            msp.add_polyline2d([al_archivo(q) for q in r.poligono], close=True, dxfattribs=capas["RECINTOS"])
            forma = Polygon(r.poligono)
            texto = f"{r.tipo.valor or 'SIN TIPO'} {forma.area:.2f} m2".upper()
            msp.add_text(texto, height=0.12 / f, dxfattribs=capas["RECINTOS"]).set_placement(
                al_archivo(forma.representative_point().coords[0]))
        for a in (a for a in p.aberturas if a.nivel_id == n.id):
            msp.add_line(*map(al_archivo, a.extremos), dxfattribs=capas["ABERTURAS"])
            msp.add_text(a.tipo.upper(), height=0.08 / f, dxfattribs=capas["ABERTURAS"]).set_placement(al_archivo(a.extremos[0]))
        for m in (m for m in p.muebles if m.nivel_id == n.id):
            msp.add_circle(al_archivo(m.posicion), 0.08 / f, dxfattribs=capas["MUEBLES"])
            msp.add_text(m.tipo.upper(), height=0.08 / f, dxfattribs=capas["MUEBLES"]).set_placement(al_archivo(m.posicion))
        if n.region:
            (x0, _), (_, y1) = n.region
            msp.add_text(MARCA, height=0.3 / f, dxfattribs=capas["BORRADOR"]).set_placement((x0, y1 + 0.4 / f))


def escribir_control(original: Path, p: Proyecto, archivo_id: str, salida: Path) -> None:
    with abrir(original) as lectura:
        agregar_control(lectura.doc, p, archivo_id)
        lectura.doc.saveas(salida)
