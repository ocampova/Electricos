"""Defectos conocidos aplicados a una planta sintética limpia. Ningún archivo es real."""
import gzip
from pathlib import Path

import ezdxf
from ezdxf.math import ConstructionArc, Matrix44, Vec2
from shapely import box, get_parts, union_all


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


def casa_con_muebles(k=1.0, unidad=6):
    """Una planta sin un solo nombre, con muebles en líneas sueltas y las puertas a medio abrir. `k`: cuántas veces su tamaño está dibujada."""
    doc = ezdxf.new("R2018")
    doc.units = unidad
    msp = doc.modelspace()

    def linea(*p):
        for a, b in zip(p, p[1:], strict=False):
            msp.add_line((a[0] * k, a[1] * k), (b[0] * k, b[1] * k))

    def caja(x, y, w, h):
        linea((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))

    def ovalo(x, y, a, b):
        msp.add_ellipse((x * k, y * k), (0, b * k), a / b)

    def puerta(x, y, r, abre):  # bisagra abajo; un arco de 60 grados, como el de algunas bibliotecas
        caja(min(x, x + abre * r), y - 0.02, r, 0.04)
        punta, cierre = Vec2(x + abre * r, y), Vec2(x, y + r)
        a, b = (punta, cierre) if abre > 0 else (cierre, punta)
        arco = ConstructionArc.from_2p_radius(a * k, b * k, a.distance(b) * k)
        msp.add_arc(arco.center, arco.radius, arco.start_angle, arco.end_angle)
    # Dos dormitorios con un baño en medio: 11 x 4, muros de 0.15.
    caja(0, 0, 11, 4)
    for x, w in ((0.15, 4.0), (4.3, 2.4), (6.85, 4.0)):
        caja(x, 0.15, w, 3.7)
    for x in (4.15, 6.7):  # los huecos de las puertas
        for e in list(msp.query("LINE")):
            a, b = e.dxf.start / k, e.dxf.end / k
            if abs(a.x - b.x) < 0.01 and min(abs(a.x - x), abs(a.x - x - 0.15)) < 0.01 and abs(a.y - b.y) > 3:
                msp.delete_entity(e)
                linea((a.x, 0.15), (a.x, 2.5))
                linea((a.x, 3.4), (a.x, 3.85))
        linea((x, 2.5), (x + 0.15, 2.5))
        linea((x, 3.4), (x + 0.15, 3.4))
    puerta(4.225, 2.5, 0.9, -1)
    puerta(6.775, 2.5, 0.9, 1)
    for x, s in ((0.2, 1), (10.8, -1)):  # las camas, con la cabecera en la pared de afuera
        caja(min(x, x + s * 1.95), 0.9, 1.95, 1.5)
        for y in (0.97, 1.7):
            caja(min(x + s * 0.05, x + s * 0.4), y, 0.35, 0.63)
    caja(5.2, 0.2, 0.45, 0.2)
    ovalo(5.425, 0.66, 0.19, 0.25)
    return doc


def casa_de_bloques():
    """Dormitorio con dos camas, cocina con ventana sobre el fregadero, y pilas. En metros, pero el archivo dice pulgadas."""
    doc = ezdxf.new("R2018")
    doc.units = 1
    msp = doc.modelspace()

    def linea(*p):
        for a, b in zip(p, p[1:], strict=False):
            msp.add_line(a, b)

    def caja(x, y, w, h):
        linea((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))

    def puerta(cierre, abierta, bisagra, grados):
        linea(bisagra, abierta)
        a, b = Vec2(cierre), Vec2(abierta)
        if (a - Vec2(bisagra)).det(b - Vec2(bisagra)) < 0:
            a, b = b, a
        arco = ConstructionArc.from_2p_angle(a, b, grados)
        msp.add_arc(arco.center, arco.radius, arco.start_angle, arco.end_angle)
    e = 0.12
    caja(0, 0, 9, e)
    caja(0, e, e, 3.76)
    caja(9 - e, e, e, 3.76)
    caja(0, 3.88, 5.2, e)
    caja(6.6, 3.88, 2.4, e)
    for y in (3.88, 3.93, 3.95, 4.0):  # la ventana sobre el fregadero
        linea((5.2, y), (6.6, y))
    caja(4, e, e, 1.0)
    caja(4, 2.0, e, 1.88)
    caja(7.4, 2.6, e, 1.28)  # entre la cocina y las pilas; la refrigeradora queda pegada
    caja(7.4, e, e, 1.6)
    puerta((4.06, 2.0), (3.18, 1.12), (4.06, 1.12), 84)
    puerta((7.46, 1.72), (8.34, 2.6), (7.46, 2.6), 95)
    for x in (0.4, 2.5):  # las camas y, en medio, dos muebles iguales
        caja(x, 1.9, 1.0, 1.95)
        caja(x + 0.2, 3.4, 0.6, 0.35)
    caja(1.42, 2.6, 0.47, 1.27)
    caja(2.01, 2.6, 0.47, 1.27)
    for y in (3.40, 3.52, 3.64, 3.76):  # el escurridor del fregadero
        linea((5.3, y), (6.5, y))
    for x in (7.04, 7.16, 7.28):
        linea((x, 2.8), (x, 3.7))
    caja(8.2, 0.3, 0.45, 0.2)
    msp.add_ellipse((8.425, 0.76), (0, 0.25), 0.19 / 0.25)
    for texto, x, y in (("DORMITORIO", 3.0, 0.9), ("COCINA", 5.6, 2.2), ("PILAS", 8.1, 3.2)):
        msp.add_text(texto, height=0.12).set_placement((x, y))
    return doc


def casa_con_vestibulo(k=1.0, capa="0", largo=1.45, puertas=3):
    """La sala se abre por un paso a un espacio chico, sin nombre, de donde salen las puertas de los dormitorios y el baño."""
    doc = ezdxf.new("R2018")
    doc.units = 6
    msp, y = doc.modelspace(), 3.15 + largo  # los cuartos van de abajo hacia arriba
    cuartos = {"DORMITORIO 1": box(0.15, 0.15, 4.0, 3.0), "DORMITORIO 2": box(0.15, y + 0.15, 4.0, y + 3), "BAÑO": box(0.15, 3.15, 2.85, y),
               "SALA COMEDOR": box(4.15, 0.15, 9, y + 3), None: box(3.0, 3.15, 4.0, y)}
    vanos = [box(3.1, 2.99, 3.9, 3.16), box(2.84, 3.3, 3.01, 4.1), box(3.1, y - 0.01, 3.9, y + 0.16)][:puertas]
    muros = box(0, 0, 9.15, y + 3.15).difference(union_all([*cuartos.values(), *vanos, box(3.99, y - 0.95, 4.16, y), box(5, -0.01, 5.9, 0.16)]))
    for g in get_parts(muros):
        for anillo in (g.exterior, *g.interiors):
            msp.add_lwpolyline([(a * k, b * k) for a, b in anillo.coords], dxfattribs={"layer": capa})
    arcos = [(3.1, 3.0, 270, 360), (2.85, 3.3, 90, 180), (3.1, y + 0.15, 0, 90)][:puertas]
    for cx, cy, a, b in [*arcos, (5, 0.15, 0, 90)]:
        msp.add_arc((cx * k, cy * k), (0.9 if cx == 5 else 0.8) * k, a, b)
    for nombre, forma in cuartos.items():
        if nombre:
            msp.add_text(nombre, height=0.15 * k).set_placement((forma.centroid.x * k - 0.5 * k, forma.centroid.y * k))
    return doc
