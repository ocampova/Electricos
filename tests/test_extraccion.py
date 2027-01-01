"""El reconocimiento de recintos contra la verdad conocida de los planos sintéticos."""
import json
import math

import ezdxf
import pytest
import sinteticos
from ezdxf import units
from ezdxf.math import Matrix44
from shapely import Polygon, affinity, box

from electricos.extract.control import MARCA, escribir_control
from electricos.extract.extraccion import reconocer
from electricos.extract.mapeo import cargar, leer
from electricos.extract.medir import medir
from electricos.flujo import revisiones
from electricos.modelo import Dato, Procedencia, Recinto


def girar(doc):
    for e in doc.modelspace():
        e.transform(Matrix44.z_rotate(math.radians(30)))
    return doc


def desordenado(doc):
    return sinteticos.en_milimetros(sinteticos.todo_en_capa_0(sinteticos.explotar(doc)), units.M)


CASOS = {"limpio": lambda d: d, "una_capa": sinteticos.todo_en_capa_0, "explotado": sinteticos.explotar,
         "desordenado": desordenado, "girado": girar, "girado_y_desordenado": lambda d: girar(desordenado(d))}


def verdad(datos, nivel, giro):
    """Los recintos correctos, por dentro de los muros."""
    escala, (x0, y0) = nivel.metros_por_unidad.valor, nivel.origen_archivo
    lista = []
    for i, c in enumerate(datos["cuartos"]):
        lados = []
        for eje, inicio, fin in (("x", c["x"], c["x"] + c["ancho"]), ("y", c["y"], c["y"] + c["largo"])):
            borde = [min(q[eje] for q in datos["cuartos"] if not q.get("exterior")),
                     max(q[eje] + q["ancho" if eje == "x" else "largo"] for q in datos["cuartos"] if not q.get("exterior"))]
            muro = [datos.get("muro_exterior", 0.15) if v in borde else datos.get("muro_interior", 0.12) for v in (inicio, fin)]
            lados.append((inicio, fin) if c.get("exterior") else (inicio + muro[0] / 2, fin - muro[1] / 2))
        (ax, bx), (ay, by) = lados
        forma = affinity.translate(affinity.rotate(box(ax, ay, bx, by), giro, origin=(0, 0)), -x0 * escala, -y0 * escala)
        tipo = cargar().recinto(c["nombre"])
        lista.append(Recinto(
            id=f"v{i}", nivel_id=nivel.id, poligono=[tuple(p) for p in forma.exterior.coords[:-1]],
            tipo=Dato[str](valor=tipo, estado="confirmado", origen="JSON"),
            exterior=Dato[bool](valor=tipo in cargar().exteriores, estado="confirmado", origen="JSON"),
            procedencia=Procedencia(origen="ingeniero", confianza=None, metodo="JSON")))
    return lista


@pytest.mark.parametrize("caso", CASOS)
def test_acierto(planta_dxf, caso):
    origen, ruta = planta_dxf
    datos = json.loads(origen.read_text(encoding="utf-8"))
    e = reconocer(CASOS[caso](ezdxf.readfile(ruta)), "arq")
    [nivel] = e.niveles
    correctos = verdad(datos, nivel, 30 if "girado" in caso else 0)
    a = medir(e.recintos, correctos)
    print(caso, a)
    assert a.con_forma == a.con_tipo == a.recintos == len(correctos)
    # Un sillón pegado a la pared, sin capas ni bloques, puede parecer un cuarto más. Sale sin nombre, para revisar.
    assert a.de_mas == 0 or ("desordenado" in caso and a.de_mas == 1 and sum(r.tipo.valor is None for r in e.recintos) == 1)
    puertas = [p for p in datos["puertas"] if p.get("tipo") != "vano"]
    vistas = {t: [o for o in e.aberturas if o.tipo == t] for t in ("puerta", "ventana", "vano")}
    assert len(vistas["puerta"]) == len(puertas) and len(vistas["ventana"]) == len(datos["ventanas"])
    assert sorted(round(math.dist(*o.extremos), 1) for o in vistas["puerta"]) == sorted(round(p["ancho"], 1) for p in puertas)
    # En el peor caso un mueble puede tapar una ventana o parecer un muro corto.
    assert "desordenado" in caso or all(o.recintos for o in e.aberturas)
    if caso == "limpio":
        assert len(vistas["vano"]) == len(datos["puertas"]) - len(puertas)
        assert len(e.muebles) == len(datos["muebles"]) and all(m.recinto_id for m in e.muebles)
        assert all(len(r.poligono) == 4 for r in e.recintos if r.exterior.valor is False), "sin nichos en las puertas"


def test_escala(planta_dxf):
    e = reconocer(ezdxf.readfile(planta_dxf[1]), "arq")
    assert (e.niveles[0].metros_por_unidad.valor, e.niveles[0].metros_por_unidad.estado) == (1.0, "detectado")
    doc = sinteticos.sin_puertas_ni_unidades(ezdxf.readfile(planta_dxf[1]))
    e = reconocer(doc, "arq")
    assert e.niveles[0].metros_por_unidad.valor is None and e.recintos == [], "sin escala no inventa medidas"
    assert e.avisos[0].codigo == "sin_escala"
    e = reconocer(doc, "arq", metros_por_unidad=1.0)
    assert e.recintos and e.niveles[0].metros_por_unidad.estado == "confirmado"
    contradice = sinteticos.en_milimetros(ezdxf.readfile(planta_dxf[1]), units.M)
    assert reconocer(contradice, "arq").niveles[0].metros_por_unidad.estado == "revisar"


def test_dos_plantas(planta_dxf):
    doc = sinteticos.dos_plantas(ezdxf.readfile(planta_dxf[1]))
    e = reconocer(doc, "arq", todas=True)
    assert [n.nombre for n in e.niveles] == ["Planta 1", "Planta 2"]
    por_nivel = [sorted(r.tipo.valor for r in e.recintos if r.nivel_id == n.id) for n in e.niveles]
    assert por_nivel[0] == por_nivel[1]


@pytest.mark.parametrize("izquierda, derecha, nombres", [
    ("PLANTA ALTA", "PLANTA BAJA", ["Planta baja", "Planta alta"]),
    ("PLANTA ARQUITECTÓNICA 1er NIVEL ESC 1:50", "PLANTA ARQUITECTÓNICA 2do NIVEL", ["Primer nivel", "Segundo nivel"]),
    ("SEGUNDO NIVEL", None, ["Segundo nivel", "Planta 2"]),
])
def test_titulos_de_las_plantas(planta_dxf, izquierda, derecha, nombres):
    doc = sinteticos.dos_plantas(ezdxf.readfile(planta_dxf[1]))
    msp = doc.modelspace()
    msp.add_text("Sube a segundo nivel", height=2).set_placement((3, 3))  # junto a las gradas: no es un título
    for x, titulo in ((2, izquierda), (102, derecha)):
        if titulo:
            msp.add_text(titulo, height=0.3).set_placement((x, -1))
    e = reconocer(doc, "arq")
    assert [n.nombre for n in e.niveles] == nombres
    en_x = [n.region[0][0] for n in e.niveles]
    assert (en_x[0] < en_x[1]) == (izquierda != "PLANTA ALTA"), "la más baja va primero"


def test_vacio():
    e = reconocer(sinteticos.vacio(), "arq")
    assert e.niveles == [] and e.avisos[0].codigo == "vacio"


@pytest.mark.parametrize("texto, tipo", [
    ("SALA-COMEDOR", "sala-comedor"), ("Dorm. Principal", "dormitorio"), ("BAÑO 1", "bano"), ("S.S.", "bano"), ("W.C.", "bano"),
    ("W.CL", "closet"), ("Cuarto de Pilas", "cuarto-pilas"), ("COCHERA", "cochera"), ("CORREDOR", "corredor"),
    ("Sala de TV", "sala-tv"), ("CUARTO DE MÁQUINAS", "cuarto-maquinas"), ("ESC. 1:50", None), ("PLANTA ARQUITECTÓNICA", None),
    ("La cocina se entrega con mueble instalado por el dueño", None)])
def test_nombres(texto, tipo):
    assert cargar().recinto(texto) == tipo


@pytest.mark.parametrize("capa, clase", [("A-MUROS", "muros"), ("A-MUROS-RELLENO", "ignorar"), ("PAREDES", "muros"),
                                         ("A_WALL_EXT", "muros"), ("COTAS MUROS", "ignorar"), ("Ventaneria", "ventanas"), ("0", None)])
def test_capas(capa, clase):
    assert cargar().capa(capa) == clase


def test_mapeo_configurable():
    m = leer("capas: {ignorar: [], muros: ['^mb$']}\nbloques: {}\nrecintos: {sala: ['^estancia$']}\nexteriores: []")
    assert m.capa("MB") == "muros" and m.recinto("Estancia") == "sala"


def test_control_no_toca_lo_original(planta_dxf, tmp_path):
    e = reconocer(ezdxf.readfile(planta_dxf[1]), "arq")
    campos = revisiones.campos_nuevos("casa")
    campos.update(archivos=[revisiones.Archivo(id="arq", rol="arquitectonico", formato="dxf", sha256="0" * 64)],
                  **{k: getattr(e, k) for k in ("niveles", "recintos", "aberturas", "muebles")})
    p = revisiones.Proyecto(**campos)
    antes = planta_dxf[1].read_bytes()
    escribir_control(planta_dxf[1], p, "arq", salida := tmp_path / "control.dxf")
    assert planta_dxf[1].read_bytes() == antes
    original, control = ezdxf.readfile(planta_dxf[1]), ezdxf.readfile(salida)
    assert not control.audit().errors
    nuevos = {x.dxf.handle: x for x in control.modelspace()}
    for x in original.modelspace():
        copia = nuevos.pop(x.dxf.handle)
        assert (copia.dxftype(), copia.dxfattribs()) == (x.dxftype(), x.dxfattribs())
    assert {x.dxf.layer for x in nuevos.values()} <= {"E-CTRL-RECINTOS", "E-CTRL-ABERTURAS", "E-CTRL-MUEBLES", "E-CTRL-BORRADOR"}
    assert MARCA in {x.dxf.text for x in nuevos.values() if x.dxftype() == "TEXT"}
    dibujados = [x for x in nuevos.values() if x.dxftype() in ("POLYLINE", "LWPOLYLINE")]
    assert len(dibujados) == len(e.recintos)


def test_unir_y_dividir():
    a, b, lejos = (Polygon(box(*c).exterior.coords) for c in ((0, 0, 3, 3), (3.12, 0, 6, 3), (9, 0, 12, 3)))
    [junto] = revisiones.unir([a, b])
    assert Polygon(junto).equals_exact(box(0, 0, 6, 3), 0.01) or abs(Polygon(junto).area - 18) < 0.05
    with pytest.raises(revisiones.CambioInvalido):
        revisiones.unir([a, lejos])
    partes = revisiones.dividir(Polygon(junto), ((2, 0.1), (2, 2.8)))
    assert sorted(round(Polygon(p).area, 1) for p in partes) == [6, 12]
    with pytest.raises(revisiones.CambioInvalido):
        revisiones.dividir(a, ((5, 0), (5, 3)))
    ele = Polygon([(0, 0), (6, 0), (6, 2), (2, 2), (2, 6), (0, 6)])
    assert sorted(round(Polygon(p).area) for p in revisiones.dividir(ele, ((0.2, 2), (1.8, 2)))) == [8, 12]
