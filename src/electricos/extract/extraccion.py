"""Convierte la lectura de un plano en niveles, recintos, aberturas y muebles del contrato."""
import math
from collections import Counter
from pathlib import Path

import shapely
from ezdxf import bbox
from ezdxf.document import Drawing
from pydantic import Field
from shapely import Polygon

from electricos.extract import repetidas
from electricos.extract.mapeo import cargar
from electricos.extract.muebles import buscar
from electricos.extract.planta import PlantaMuyGrande, Vista, leer_planta, recintos_de, trazos_de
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


CONFIRMAN = {"cama", "inodoro", "fregadero", "sofa", "comedor", "cocina", "gradas"}  # los que casi no se confunden, para saber la escala
TITULO_A_M = 4  # un título puede quedar separado de su planta


def _titulos(doc: Drawing, cajas: list[tuple], metros: float) -> dict[int, str]:
    """El título escrito junto a cada caja (x0, y0, x1, y1), en unidades del archivo, si dice qué planta es."""
    m, mejor = cargar(), {}
    for e in doc.modelspace().query("TEXT MTEXT"):
        if not (nombre := m.planta(e.plain_text())):
            continue
        caja = bbox.extents([e], fast=True)
        p = caja.center if caja.has_data else e.dxf.insert

        def lejos(i: int, p=p) -> float:
            x0, y0, x1, y1 = cajas[i]
            return max(x0 - p.x, p.x - x1, 0) + max(y0 - p.y, p.y - y1, 0)
        i = min(range(len(cajas)), key=lejos)
        alto = e.dxf.char_height if e.dxftype() == "MTEXT" else e.dxf.height
        if lejos(i) * metros <= TITULO_A_M and alto > mejor.get(i, (0, ""))[0]:  # el título es el texto más grande
            mejor[i] = alto, nombre
    return {i: nombre for i, (_, nombre) in mejor.items()}


def _titular(doc: Drawing, niveles: list[Nivel], metros: float) -> list[Nivel]:
    """Nombra cada planta con su título y las ordena de abajo hacia arriba."""
    son = _titulos(doc, [(*n.region[0], *n.region[1]) for n in niveles], metros)
    mejor = {niveles[i].id: nombre for i, nombre in son.items()}
    veces: dict[str, int] = {}
    salida = []
    for i, n in enumerate(sorted(niveles, key=lambda n: n.region[0][0]), 1):  # sin título, de izquierda a derecha
        nombre = mejor[n.id] if n.id in mejor else f"Planta {i}"
        veces[nombre] = veces.get(nombre, 0) + 1
        salida.append(n.model_copy(update={"nombre": nombre if veces[nombre] == 1 else f"{nombre} ({veces[nombre]})"}))
    return cargar().de_abajo_arriba(salida)


def _sin_repetidas(doc: Drawing, e: Extraccion, metros: float) -> None:
    """Deja una sola copia de cada casa, la que mejor se leyó, y avisa. Con ella se van los detalles que tenga al lado."""
    todas = repetidas.casas(e.niveles, e.recintos, e.aberturas, e.muebles)
    if len(todas) < 2:
        return
    origen = {n.id: n.origen_archivo for n in e.niveles}
    cajas = [tuple(origen[c.nivel][k % 2] + v / metros for k, v in enumerate(c.zona.bounds)) for c in todas]
    for i, nombre in _titulos(doc, cajas, metros).items():
        todas[i].titulo = nombre
    copias, dudosas = repetidas.escoger(todas)
    if copias:
        fuera = [c for c, _ in copias]
        r = repetidas.Reparto(todas, fuera)
        solo_copias = {c.nivel for c in fuera} - {c.nivel for c in todas if not any(c is x for x in fuera)}
        vivos = {n.id for n in e.niveles} - solo_copias
        e.niveles = [n for n in e.niveles if n.id in vivos]

        def queda(nivel: str, q: Punto) -> bool:
            return nivel in vivos and not r.sobra(nivel, q)
        e.recintos = [x for x in e.recintos if queda(x.nivel_id, _punto(Polygon(x.poligono).representative_point().coords[0]))]
        e.aberturas = [x for x in e.aberturas if queda(x.nivel_id, repetidas.medio(*x.extremos))]
        e.muebles = [x for x in e.muebles if queda(x.nivel_id, x.posicion)]
        e.avisos = [x for x in e.avisos if x.nivel_id is None or x.nivel_id in vivos and (x.punto is None or queda(x.nivel_id, x.punto))]
        veces = Counter(id(buena) for _, buena in copias)
        for n in e.niveles:  # dos pisos en un dibujo se repiten juntos: es una copia, no dos
            cuantas = max((veces[id(c)] for c in todas if c.nivel == n.id), default=0)
            e.avisos += [Aviso(nivel_id=n.id, codigo="casa_repetida")] * cuantas
    e.avisos += [Aviso(nivel_id=c.nivel, codigo="casa_parecida", tipo=otra.nivel) for c, otra in dudosas]


def _escala_por_muebles(doc: Drawing, candidatas: list[float]) -> float | None:
    """La escala en que más muebles distintos miden lo que miden de verdad. None si no hay una clara."""
    trazos, puntos = trazos_de(doc), {}
    for f in dict.fromkeys(candidatas):
        puntos[f] = len({s.tipo for s in buscar([([(x * f, y * f) for x, y in v], c) for v, c in trazos])} & CONFIRMAN)
    if not puntos:
        return None
    mejor = max(puntos, key=puntos.get)
    return mejor if puntos[mejor] >= 2 and sum(n == puntos[mejor] for n in puntos.values()) == 1 else None


def _escala(doc: Drawing, indicada: float | None) -> Dato[Positivo]:
    if indicada:
        return Dato[Positivo](valor=indicada, estado="confirmado", origen="una medida indicada por una persona")
    u = unidades(doc)
    if u.declarada and (u.estado == "contradice" or not u.estimada):  # una cama y un inodoro miden casi lo mismo en todas las casas
        base = geo.METROS_POR_UNIDAD[u.declarada]
        # Sin puertas que lo confirmen, la unidad del archivo puede ser la que AutoCAD trae puesta.
        otras = [geo.METROS_POR_UNIDAD[u.estimada]] if u.estimada else list(geo.METROS_POR_UNIDAD.values())
        if f := _escala_por_muebles(doc, [base, *(base / k for k in geo.AMPLIACIONES), *otras]):
            return Dato[Positivo](valor=round(f, 9), estado="revisar", origen="el tamaño de los muebles dibujados")
    if u.estado == "contradice" and (k := geo.veces_ampliada(geo.radios_de_puerta(doc), u.declarada, u.estimada)):
        return Dato[Positivo](valor=round(geo.METROS_POR_UNIDAD[u.declarada] / k, 9), confianza=u.proporcion, estado="revisar",
                              origen=f"el ancho de {u.puertas_usadas} puertas: la casa está dibujada a {k:g} veces su tamaño")
    if u.estimada:
        return Dato[Positivo](valor=geo.METROS_POR_UNIDAD[u.estimada], confianza=u.proporcion,
                              estado="revisar" if u.estado == "contradice" else "detectado",
                              origen=f"el ancho de {u.puertas_usadas} puertas")
    if a := geo.puertas_ampliadas(doc):
        unidad, veces, n, proporcion = a
        return Dato[Positivo](valor=round(geo.METROS_POR_UNIDAD[unidad] / veces, 9), confianza=round(proporcion, 2), estado="revisar",
                              origen=f"el ancho de {n} puertas: la casa está dibujada a {veces:g} veces su tamaño")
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
        origen = "texto del plano" if uno else VARIOS + ", ".join(r.tipos) if r.tipos else "sin nombre"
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
        if en is None and m.zona is not None:  # el mostrador o el clóset puede no ser parte del contorno del cuarto
            en = max(((f.buffer(0.1).intersection(m.zona).area, i) for i, f in formas if f.buffer(0.1).intersects(m.zona)), default=(0, None))[1]
        if en is None and m.zona is not None and m.tipo == "lavatorio":  # el borde de los muebles puede recortar un baño chico
            en = min(((f.distance(m.zona), i) for i, f in formas if f.distance(m.zona) < 0.3), default=(0, None))[1]
        if en:  # los de una tabla de símbolos quedan fuera de la casa
            e.muebles.append(Mueble(
                id=f"{nivel}-m{len(e.muebles) + 1}", nivel_id=nivel, recinto_id=en, tipo=m.tipo, posicion=_punto((m.x, m.y)),
                rotacion_grados=m.giro,
                procedencia=Procedencia(origen="detectado", confianza=0.9 if m.zona is None else 0.7, metodo=m.metodo, handles=[m.handle])))
    # Lo reconocido por su forma cerca de un inodoro vale solo si está en su cuarto. Ahí, un mueble con pila es el lavatorio.
    banos = {m.recinto_id for m in e.muebles if m.tipo == "inodoro"}
    e.muebles = [m for m in e.muebles if m.tipo not in ("lavatorio", "ducha") or m.procedencia.metodo != "forma dibujada" or m.recinto_id in banos]
    sin = banos - {m.recinto_id for m in e.muebles if m.tipo == "lavatorio"}
    e.muebles = [m.model_copy(update={"tipo": "lavatorio"}) if m.recinto_id in sin and m.tipo in ("pila", "fregadero") else m for m in e.muebles]
    e.avisos += [Aviso(nivel_id=nivel, codigo="nombre_sin_recinto", tipo=r.tipo, punto=_punto((r.x, r.y)))
                 for r in v.sin_contorno]
    if v.recintos and not v.muros_por_capa:
        e.avisos.append(Aviso(nivel_id=nivel, codigo="sin_capas_de_muros"))
    return e


VARIOS = "varios nombres: "
# Qué cuarto es por lo que tiene adentro.
POR_MUEBLE = {"inodoro": "bano", "ducha": "bano", "cama": "dormitorio", "lavadora": "cuarto-pilas", "secadora": "cuarto-pilas", "pila": "cuarto-pilas",
              "cocina": "cocina", "refrigeradora": "cocina", "vehiculo": "cochera", "comedor": "comedor", "sofa": "sala",
              "fregadero": "cocina", "closet": "closet", "gradas": "gradas"}
# Un dormitorio también tiene clóset o un sillón, y una cocina, una pila: lo que manda, y lo que puede acompañarlo.
ACOMPANAN = {"bano": {"closet", "cocina", "cuarto-pilas"}, "dormitorio": {"closet", "sala"}, "cocina": {"cuarto-pilas"}, "cuarto-pilas": {"closet"},
             "sala": {"gradas", "closet"}, "comedor": {"gradas", "closet"}, "sala-comedor": {"gradas", "closet", "cuarto-pilas"}}
CAMA_M = (0.9, 1.85, 2.15)  # el ancho menor, y el largo mínimo y máximo
COCINA_MAX_M2 = 25  # más grande es un solo ambiente con la sala y el comedor
CHICO_M2 = {"closet": 12, "gradas": 15, "cuarto-pilas": 20, "bano": 20}  # más grande es otra cosa que además tiene eso


def _por_lo_que_tiene(votos: set[str], area: float) -> str | None:
    """El único tipo de cuarto que explica todo lo que hay adentro."""
    if len(sociales := votos & {"sala", "comedor", "cocina"}) > 1:  # un solo ambiente
        votos = votos - sociales | {"sala-comedor"}
    elif "cocina" in votos and area > COCINA_MAX_M2:
        votos = votos - {"cocina"} | {"sala-comedor"}
    posibles = [t for t in votos if votos - {t} <= ACOMPANAN.get(t, set())]
    return posibles[0] if len(posibles) == 1 and area <= CHICO_M2.get(posibles[0], math.inf) else None


def _casas(v: Vista) -> list[list]:
    """Los cuartos de cada casa. Un detalle o una tabla también encierran espacios, pero no tienen puertas ni ventanas."""
    if not v.recintos:
        return []
    zonas = shapely.get_parts(shapely.union_all([r.poligono.buffer(0.5) for r in v.recintos]))
    salida = []
    for z in zonas:
        suyos = [r for r in v.recintos if z.contains(r.poligono.representative_point())]
        aberturas = sum(a.tipo != "vano" and z.intersects(shapely.LineString([a.a, a.b])) for a in v.aberturas)
        amueblados = sum(any(r.poligono.buffer(0.1).contains(shapely.Point(m.x, m.y)) for m in v.muebles) for r in suyos)
        if amueblados >= 2 or aberturas >= 2 and (len(suyos) >= 3 or amueblados):
            salida.append(suyos)
    return salida


def _tiene_cama(cuarto: Polygon, rayas: list) -> bool:
    """Un rectángulo del tamaño de una cama, con espacio alrededor."""
    if cuarto.area < 6:
        return False
    dentro = cuarto.buffer(0.02)
    suyas = [r for r in rayas if CAMA_M[0] <= math.dist(r[:2], r[2:]) <= CAMA_M[2] and dentro.covers(shapely.LineString([r[:2], r[2:]]))]
    lados = shapely.union_all([shapely.LineString([r[:2], r[2:]]).buffer(0.06) for r in suyas]) if len(suyas) >= 4 else None
    for i, r in enumerate(suyas):
        a, b = sorted((r[:2], r[2:]))
        for s in suyas[i + 1:]:
            c, d = sorted((s[:2], s[2:]))
            largo, alto = math.dist(a, b), math.dist(a, c)
            menor, mayor = sorted((largo, alto))
            if not (menor >= CAMA_M[0] and CAMA_M[1] <= mayor <= CAMA_M[2]) or abs(math.dist(b, d) - alto) > 0.1 or abs(math.dist(c, d) - largo) > 0.1:
                continue
            if abs(math.dist(a, d) - math.hypot(largo, alto)) > 0.1:  # no es un rectángulo
                continue
            cama = Polygon([a, b, d, c])
            orillas = [shapely.LineString(x) for x in ((a, b), (b, d), (d, c), (c, a))]
            libres = sum(o.centroid.distance(cuarto.exterior) >= 0.4 for o in orillas)
            if libres >= 3 and cama.area < 0.5 * cuarto.area and all(o.intersection(lados).length > 0.8 * o.length for o in orillas):
                return True
    return False


def _deducir(e: Extraccion, v: Vista, pistas: list[tuple[str, tuple[float, float]]]) -> None:
    """Nombra los cuartos sin rótulo, o con varios, cuando lo que tienen adentro no deja duda."""
    for i, r in enumerate(e.recintos):
        rotulos = set(r.tipo.origen.removeprefix(VARIOS).split(", ")) if r.tipo.origen.startswith(VARIOS) else set()
        if r.tipo.valor or not rotulos and r.tipo.origen != "sin nombre":
            continue
        forma = Polygon(r.poligono)
        votos = {POR_MUEBLE[m.tipo] for m in e.muebles if m.recinto_id == r.id and m.tipo in POR_MUEBLE} | rotulos
        votos |= {t for t, q in pistas if forma.buffer(0.1).contains(shapely.Point(q))}
        if votos <= {"closet"} and _tiene_cama(forma, v.rayas):
            votos.add("dormitorio")
        if not (tipo := _por_lo_que_tiene(votos, forma.area)):
            continue
        e.recintos[i] = r.model_copy(update={"tipo": Dato[str](valor=tipo, estado="revisar", origen="lo que tiene adentro"),
                                             "exterior": Dato[bool](valor=False, estado="revisar", origen=r.procedencia.metodo)})


def _leer_casas(doc: Drawing, escala: float, caja: tuple, id_: str, pistas: list) -> list[tuple[str, tuple, Extraccion]]:
    """Cada casa de un dibujo, leída otra vez sin los detalles y tablas de al lado: (id, región, lo leído)."""
    v, salida = leer_planta(doc, escala, caja), []
    casas = _casas(v)
    if not casas:
        return [(id_, caja, _contrato(v, id_))]
    for i, suyos in enumerate(casas):
        x0, y0, x1, y1 = shapely.union_all([r.poligono for r in suyos]).buffer(1.5).bounds
        region = tuple(max(a, b) if k < 2 else min(a, b) for k, (a, b) in enumerate(
            zip((caja[0] + x0 / escala, caja[1] + y0 / escala, caja[0] + x1 / escala, caja[1] + y1 / escala), caja)))
        otra = leer_planta(doc, escala, region)
        nombre = id_ if len(casas) == 1 else f"{id_}-{i + 1}"
        e = _contrato(otra, nombre)
        _deducir(e, otra, [(t, ((x - region[0]) * escala, (y - region[1]) * escala)) for t, x, y in pistas])
        if e.recintos:
            salida.append((nombre, region, e))
    return salida


def reconocer(doc: Drawing, archivo_id: str, metros_por_unidad: float | None = None, pistas: list[tuple[str, float, float]] | None = None,
              todas: bool = False) -> Extraccion:
    """Un nivel por cada dibujo separado del modelo que tenga recintos.

    Con `pistas` (un plano ya hecho, que nadie va a revisar) separa la casa de los detalles y usa lo escrito junto a los símbolos para nombrar los cuartos.
    De una casa dibujada varias veces queda una sola copia, salvo con `todas`.
    """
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
        if escala.valor and pistas is not None:
            try:
                for otro, region, e in _leer_casas(doc, escala.valor, caja, id_, pistas):
                    if e.recintos:
                        total.niveles.append(nivel.model_copy(update={"id": otro, "region": (region[:2], region[2:]), "origen_archivo": region[:2]}))
                        for campo in ("recintos", "aberturas", "muebles", "avisos"):
                            getattr(total, campo).extend(getattr(e, campo))
                    else:
                        vacios.append((nivel, e.avisos))
            except PlantaMuyGrande:
                vacios.append((nivel, [Aviso(nivel_id=id_, codigo="muy_grande")]))
            continue
        if escala.valor:
            try:
                v = leer_planta(doc, escala.valor, caja)
                parte = _contrato(v, id_)
                _deducir(parte, v, [])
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
        if pistas is None and not todas:
            _sin_repetidas(doc, total, escala.valor)
        total.niveles = _titular(doc, total.niveles, escala.valor)
    return total


def reconocer_archivo(ruta: Path, archivo_id: str, metros_por_unidad: float | None = None, todas: bool = False) -> Extraccion:
    with abrir(ruta) as lectura:
        return reconocer(lectura.doc, archivo_id, metros_por_unidad, todas=todas)
