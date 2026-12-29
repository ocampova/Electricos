"""Defectos conocidos aplicados a una planta sintética limpia. Ningún archivo es real."""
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
