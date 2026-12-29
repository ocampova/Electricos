"""Convierte la lectura de un plano en niveles, recintos, aberturas y muebles del contrato."""
from pathlib import Path

import shapely
from ezdxf import bbox
from ezdxf.document import Drawing
from pydantic import Field
from shapely import Polygon

from electricos.extract.mapeo import cargar
from electricos.extract.planta import PlantaMuyGrande, Vista, leer_planta, recintos_de
from electricos.ingest import geometria as geo
from electricos.ingest.diagnostico import MAX_ENTIDADES_GEOMETRIA, unidades
from electricos.ingest.lectura import abrir
from electricos.modelo import Abertura, Dato, Id, Modelo, Mueble, Nivel, Positivo, Procedencia, Punto, Recinto, Texto


class Aviso(Modelo):
    """Algo que el programa no pudo resolver y conviene mirar."""

    nivel_id: Id | None
    codigo: Texto
    tipo: str | None = None
    punto: Punto | None = None


class Extraccion(Modelo):
    niveles: list[Nivel]
    recintos: list[Recinto]
    aberturas: list[Abertura]
    muebles: list[Mueble]
    avisos: list[Aviso] = Field(default=[])


def _punto(p) -> Punto:
    return round(float(p[0]), 3), round(float(p[1]), 3)


TITULO_A_M = 4  # un título puede quedar separado de su planta


def _titular(doc: Drawing, niveles: list[Nivel], metros: float) -> list[Nivel]:
    """Nombra cada planta con el título escrito junto a ella y las ordena de abajo hacia arriba."""
    m, mejor = cargar(), {}
    for e in doc.modelspace().query("TEXT MTEXT"):
        if not (nombre := m.planta(e.plain_text())):
            continue
        caja = bbox.extents([e], fast=True)
        p = caja.center if caja.has_data else e.dxf.insert

        def lejos(n: Nivel, p=p) -> float:
            (x0, y0), (x1, y1) = n.region
            return max(x0 - p.x, p.x - x1, 0) + max(y0 - p.y, p.y - y1, 0)
        n = min(niveles, key=lejos)
        alto = e.dxf.char_height if e.dxftype() == "MTEXT" else e.dxf.height
        if lejos(n) * metros <= TITULO_A_M and alto > mejor.get(n.id, (0, ""))[0]:  # el título es el texto más grande
            mejor[n.id] = alto, nombre
    veces: dict[str, int] = {}
    salida = []
    for i, n in enumerate(sorted(niveles, key=lambda n: n.region[0][0]), 1):  # sin título, de izquierda a derecha
        nombre = mejor[n.id][1] if n.id in mejor else f"Planta {i}"
        veces[nombre] = veces.get(nombre, 0) + 1
        salida.append(n.model_copy(update={"nombre": nombre if veces[nombre] == 1 else f"{nombre} ({veces[nombre]})"}))
    return m.de_abajo_arriba(salida)


def _escala(doc: Drawing, indicada: float | None) -> Dato[Positivo]:
    if indicada:
        return Dato[Positivo](valor=indicada, estado="confirmado", origen="una medida indicada por una persona")
    u = unidades(doc)
    if u.estimada:
        return Dato[Positivo](valor=geo.METROS_POR_UNIDAD[u.estimada], confianza=u.proporcion,
                              estado="revisar" if u.estado == "contradice" else "detectado",
                              origen=f"el ancho de {u.puertas_usadas} puertas")
    if u.declarada:
        return Dato[Positivo](valor=geo.METROS_POR_UNIDAD[u.declarada], estado="revisar", origen="la unidad declarada en el archivo")
    return Dato[Positivo](valor=None, estado="revisar", origen="sin datos")


def _contrato(v: Vista, nivel: str) -> Extraccion:
    e = Extraccion(niveles=[], recintos=[], aberturas=[], muebles=[])
    formas: list[tuple[str, Polygon]] = []
    orden = sorted(v.recintos, key=lambda r: (-round(r.poligono.bounds[3]), r.poligono.bounds[0]))  # de arriba abajo
    for i, r in enumerate(orden, 1):
        id_ = f"{nivel}-r{i}"
        formas.append((id_, r.poligono))
        uno = len(r.tipos) == 1
        origen = "texto del plano" if uno else "varios nombres: " + ", ".join(r.tipos) if r.tipos else "sin nombre"
        estado = "detectado" if uno else "revisar"
        e.recintos.append(Recinto(
            id=id_, nivel_id=nivel, poligono=[_punto(p) for p in r.poligono.exterior.coords[:-1]],
            tipo=Dato[str](valor=r.tipos[0] if uno else None, estado=estado, origen=origen),
            exterior=Dato[bool](valor=r.exterior if uno else None, estado=estado, origen=r.metodo),
            procedencia=Procedencia(origen="detectado", confianza=r.confianza, metodo=r.metodo, handles=r.handles)))
    for i, o in enumerate(v.aberturas, 1):
        a, b = _punto(o.a), _punto(o.b)
        e.aberturas.append(Abertura(
            id=f"{nivel}-a{i}", nivel_id=nivel, tipo=o.tipo, extremos=(a, b), recintos=recintos_de(a, b, formas),
            bisagra=o.bisagra and _punto(o.bisagra),
            procedencia=Procedencia(origen="detectado", confianza=o.confianza, metodo=o.metodo, handles=o.handles)))
    for m in v.muebles:
        punto = shapely.Point(m.x, m.y)
        en = next((i for i, f in formas if f.buffer(0.05).contains(punto)), None)
        if en:  # los de una tabla de símbolos quedan fuera de la casa
            e.muebles.append(Mueble(
                id=f"{nivel}-m{len(e.muebles) + 1}", nivel_id=nivel, recinto_id=en, tipo=m.tipo, posicion=_punto((m.x, m.y)),
                rotacion_grados=m.giro,
                procedencia=Procedencia(origen="detectado", confianza=0.9, metodo="nombre del bloque", handles=[m.handle])))
    e.avisos += [Aviso(nivel_id=nivel, codigo="nombre_sin_recinto", tipo=r.tipo, punto=_punto((r.x, r.y)))
                 for r in v.sin_contorno]
    if v.recintos and not v.muros_por_capa:
        e.avisos.append(Aviso(nivel_id=nivel, codigo="sin_capas_de_muros"))
    return e


def reconocer(doc: Drawing, archivo_id: str, metros_por_unidad: float | None = None) -> Extraccion:
    """Un nivel por cada dibujo separado del modelo que tenga recintos."""
    total = Extraccion(niveles=[], recintos=[], aberturas=[], muebles=[])
    escala = _escala(doc, metros_por_unidad)
    msp = doc.modelspace()
    cajas = [c for _, c in geo.cajas(msp)] if len(msp) <= MAX_ENTIDADES_GEOMETRIA else []
    if not cajas:
        total.avisos.append(Aviso(nivel_id=None, codigo="muy_grande" if len(msp) else "vacio"))
        return total
    x0, y0, x1, y1 = geo.union(cajas)
    grupos = geo.dibujos_separados(cajas, 1 / escala.valor if escala.valor else max(x1 - x0, y1 - y0) / 30)
    vacios = []
    for i, (caja, _) in enumerate(grupos, 1):
        id_ = f"{archivo_id[:8]}-n{i}"
        nivel = Nivel(id=id_, archivo_id=archivo_id, nombre=f"Planta {len(total.niveles) + 1}", espacio="model",
                      region=(caja[:2], caja[2:]), metros_por_unidad=escala, origen_archivo=caja[:2], rotacion_grados=0)
        parte = Extraccion(niveles=[], recintos=[], aberturas=[], muebles=[])
        if escala.valor:
            try:
                parte = _contrato(leer_planta(doc, escala.valor, caja), id_)
            except PlantaMuyGrande:
                parte.avisos.append(Aviso(nivel_id=id_, codigo="muy_grande"))
        if parte.recintos:
            total.niveles.append(nivel)
            for campo in ("recintos", "aberturas", "muebles", "avisos"):
                getattr(total, campo).extend(getattr(parte, campo))
        else:
            vacios.append((nivel, parte.avisos))
    if not total.niveles:  # para que una persona pueda dibujarlos o indicar la escala
        nivel, avisos = vacios[0]
        total.niveles.append(nivel)
        total.avisos += avisos or [Aviso(nivel_id=nivel.id, codigo="sin_recintos" if escala.valor else "sin_escala")]
    elif escala.valor:
        total.niveles = _titular(doc, total.niveles, escala.valor)
    return total


def reconocer_archivo(ruta: Path, archivo_id: str, metros_por_unidad: float | None = None) -> Extraccion:
    with abrir(ruta) as lectura:
        return reconocer(lectura.doc, archivo_id, metros_por_unidad)
