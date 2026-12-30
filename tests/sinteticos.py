"""Defectos conocidos aplicados a una planta sintética limpia. Ningún archivo es real."""
import gzip
from pathlib import Path

import ezdxf
from ezdxf.math import Matrix44


def explotar(doc):
    """Explota todos los bloques del modelo, como el comando EXPLODE."""
    msp = doc.modelspace()
    for insert in list(msp.query("INSERT")):
        insert.explode()
    return doc


def en_milimetros(doc, declarar):
    """Escala el dibujo a milímetros. `declarar` es el valor de $INSUNITS."""
    m = Matrix44.scale(1000)
    for e in doc.modelspace():
        e.transform(m)
    doc.units = declarar
    return doc


def todo_en_capa_0(doc):
    for e in doc.modelspace():
        e.dxf.layer = "0"
    return doc


def con_xref(doc):
    doc.add_xref_def(r"C:\Clientes\Nombre Privado\topografia.dwg", "TOPO")
    doc.modelspace().add_blockref("TOPO", (0, 0))
    return doc


def dos_plantas(doc):
    """Copia la planta 100 m a la derecha, como un segundo nivel en el mismo modelo."""
    msp = doc.modelspace()
    for e in list(msp):
        if e.dxftype() != "DIMENSION":
            copia = e.copy()
            msp.add_entity(copia)
            copia.translate(100, 0, 0)
    return doc


def sin_puertas_ni_unidades(doc):
    msp = doc.modelspace()
    for e in list(msp.query('INSERT[name=="PUERTA"]')):
        msp.delete_entity(e)
    doc.units = 0
    return doc


def vacio():
    return ezdxf.new("R2018")


def lamina_en_bloque(casa_dxf, proyecto):
    """Las luces y las tomas como las entregan algunas oficinas: cada lámina en un solo bloque de una capa eléctrica,
    ampliada al doble, con los símbolos en líneas sueltas y los cuartos sin nombre."""
    doc = ezdxf.readfile(casa_dxf)
    msp = doc.modelspace()
    nivel = proyecto.niveles[0]
    metros, (x0, y0) = nivel.metros_por_unidad.valor, nivel.origen_archivo
    for e in list(msp):
        if e.dxftype() in ("TEXT", "MTEXT", "DIMENSION"):
            msp.delete_entity(e)
    casa = list(msp)

    def toma(b, x, y):
        b.add_circle((x, y), 0.1, dxfattribs={"layer": "ELECTRICO"})
        for d in (-0.03, 0.03):
            b.add_line((x - 0.1, y + d), (x + 0.13, y + d), dxfattribs={"layer": "ELECTRICO"})

    def luz(b, x, y):
        for r in (0.1, 0.056):
            b.add_circle((x, y), r, dxfattribs={"layer": "ELECTRICO"})

    def apagador(b, x, y):
        b.add_text("S", height=0.12, dxfattribs={"layer": "ELECTRICO"}).set_placement((x, y))
        b.add_line((x + 0.12, y - 0.1), (x + 0.12, y + 0.2), dxfattribs={"layer": "ELECTRICO"})

    leyenda = ((toma, "TOMACORRIENTE DOBLE CON POLO A TIERRA, 120 VCA, A 0.40mts S.N.P.T."), (luz, "LUMINARIA LED, 12 W, 120 VCA, EMPOTRADA EN EL CIELO"),
               (apagador, "INTERRUPTOR SENCILLO, 120 VCA, 15 AMP, A 1.10mts S.N.P.T."))
    for i, tipos in enumerate((("luz", "apagador"), ("toma",))):
        b = doc.blocks.new(f"LAMINA {i}")
        for e in casa:
            b.add_entity(e.copy())
        for d in proyecto.dispositivos:
            if d.tipo in tipos:
                {"luz": luz, "apagador": apagador, "toma": toma}[d.tipo](b, d.posicion[0] / metros + x0, d.posicion[1] / metros + y0)
        for k, (dibujar, texto) in enumerate(leyenda):
            dibujar(b, -30, -k)
            b.add_text(texto, height=0.15, dxfattribs={"layer": "ELECTRICO"}).set_placement((-29.4, -k - 0.05))
        msp.add_blockref(b.name, (i * 140, 0), dxfattribs={"layer": "ELECTRICO", "xscale": 2, "yscale": 2, "zscale": 2})
    for e in casa:
        msp.delete_entity(e)
    return doc


def dwg() -> bytes:
    """La planta sintética de dos recámaras en DWG 2018. La escribió acad-ts, no AutoCAD."""
    return gzip.decompress((Path(__file__).parent / "plantas" / "casa_2_recamaras.dwg.gz").read_bytes())
