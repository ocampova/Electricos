"""Lee un plano eléctrico ya hecho: qué símbolos tiene, dónde están y sobre qué cuartos.

Un símbolo se reconoce por el nombre de su bloque o por la simbología del plano. Los demás se guardan sin tipo, con su
dibujo, para que una persona diga qué son. Aquí no se decide nada sobre la propuesta: solo se lee.
"""
import hashlib
import math
import re
from collections import defaultdict
from pathlib import Path

from ezdxf import bbox
from ezdxf.document import Drawing
from ezdxf.entities import Insert
from ezdxf.protocols import virtual_entities
from pydantic import Field

from electricos.diseno.catalogo import catalogo
from electricos.extract.extraccion import Extraccion, _escala, reconocer
from electricos.extract.mapeo import cargar, normalizar
from electricos.extract.planta import _vertices
from electricos.extract.sueltos import INTEMPERIE, abrir_laminas, juntar_simbolos
from electricos.ingest.lectura import abrir
from electricos.modelo import Modelo

VERSION = 6  # sube cuando el lector reconoce más: los planos ya subidos se vuelven a leer
TAMANO_M = (0.04, 1.6)  # lo que puede medir un símbolo; lo mayor es un plano metido en un bloque
PROFUNDIDAD = 3
MAX_SIMBOLOS = 6000
MAX_FORMAS = 200
MAX_PUNTOS = 500
SIN_NOMBRE = re.compile(r"^\*|^a\$c|^(bloque|block|nuevo ?bloque|new ?block)?[ _-]*\d+$", re.I)
ALTURA = re.compile(r"(?:\ba|\bh|\baltura|\balt)\s*[=:.]?\s*(\d{1,3}(?:[.,]\d+)?)\s*(cm|mts?|m)\b")
SOBRE_PISO = re.compile(r"s\.? ?n\.? ?p\.? ?t|^h\s*=")
PROPIO = re.compile(r"^e (" + "|".join(sorted((k.replace("-", " ") for k in catalogo().tipos), key=len, reverse=True)) + r")( \d+)?$")

# El circuito escrito en el plano: "TA/ 1", "T1-C1" o "C-1". Un número solo puede ser otra cosa.
ROTULO = re.compile(r"^(?:([A-Z]{1,3}\d?)\s*/\s*C?|(T[A-Z0-9]{0,3})\s*-\s*C?|(?:C|CTO|CIRC)\.?\s*-?\s*)(\d{1,2})(?:-\d{1,2})*$")
JUNTO_M = 1.5  # del rótulo a su símbolo: suele ir en la punta de la flecha
DE_CIRCUITO = ("CIRCUITO", "CIRC", "CTO", "CKT", "CIRCUIT")
# Una fila del cuadro del tablero: el número, "ILUMINACION INTERIOR" y sus valores.
FILA_LUCES = re.compile(r"^(?:(\d{1,2})\s+)?(?:circuitos? (?:de )?)?(?:ilumina|alumbra|luces|luminaria|lampara)(?!.*(?:emergencia|minima))")
NUMERO = re.compile(r"^(?:c(?:to|irc)?\.?\s*-?\s*)?\d{1,2}(?:\s*[-,y]\s*\d{1,2})*$")


# Lo que se escribe junto a una salida especial dice en qué cuarto está.
PISTAS = {"SEC": "cuarto-pilas", "SECADORA": "cuarto-pilas", "LAV": "cuarto-pilas", "LAVADORA": "cuarto-pilas",
          "HOR": "cocina", "HORNO": "cocina", "COC": "cocina", "COCINA": "cocina", "SALIDA EXTRACTOR": "cocina"}


class Forma(Modelo):
    """Un símbolo distinto del plano."""

    clave: str = Field(description="El nombre del bloque o, si no dice nada, una huella de su dibujo.")
    tipo: str | None = Field(description="Tipo del catálogo, 'ninguno' si no se propone, o null si no se sabe.")
    segun: str | None = Field(description="'nombre', 'simbología', 'dibujo' o 'IA'.")
    descripcion: str | None
    altura_m: float | None
    electrica: bool = Field(description="Está en una capa eléctrica.")
    letras: str
    trazo: str = Field(pattern=r"^[ML0-9 -]*$")


class Simbolo(Modelo):
    """Una inserción, en unidades del archivo."""

    forma: int
    x: float
    y: float
    altura_m: float | None
    id: str | None = Field(description="El que puso el programa, si el plano salió de aquí.")
    circuito: str | None = Field(default=None, description="El que tiene escrito al lado, con su tablero si lo dice.")


class LecturaElectrica(Modelo):
    version: int = Field(default=1, description="Con qué versión del lector se hizo.")
    planta: Extraccion
    formas: list[Forma]
    simbolos: list[Simbolo]
    mirada: bool = Field(default=False, description="El asistente ya vio los símbolos que faltaban.")
    costumbres: list[str] = Field(default=[], description="Cómo ubica las cosas esta oficina, según el asistente.")
    luces_en_cuadro: int | None = Field(default=None, description="Cuántos circuitos de luces tiene el cuadro del tablero.")


def altura_de(texto: str) -> float | None:
    """La altura de montaje que dice un texto, en metros."""
    if not (m := ALTURA.search(normalizar(texto))):
        return None
    v = float(m[1].replace(",", ".")) * (0.01 if m[2] == "cm" else 1)
    return round(v, 2) if 0.1 <= v <= 3 else None


def _nombre(e: Insert, doc: Drawing) -> str:
    """El nombre que ve la persona: sin el prefijo de una referencia unida, y el del bloque dinámico original."""
    nombre = e.dxf.name
    if nombre.startswith("*") and (b := doc.blocks.get(nombre)) is not None:
        try:
            for codigo, valor in b.block_record.get_xdata("AcDbBlockRepBTag"):
                if codigo == 1005 and (origen := doc.entitydb.get(valor)) is not None:
                    nombre = origen.dxf.name
        except Exception:  # sin esa marca es un bloque anónimo cualquiera
            pass
    return re.split(r"\$\d+\$|\|", nombre)[-1]


def _dibujo(doc: Drawing, nombre: str) -> tuple[str, str]:
    """El bloque como ruta SVG en un cuadro de 100 x 100, y las letras que lleva dentro."""
    lineas, letras = [], []

    def ver(entidades, nivel: int) -> None:
        for e in entidades:
            try:
                if e.dxftype() in ("TEXT", "MTEXT"):
                    letras.append(e.plain_text().strip())
                elif e.dxftype() in ("CIRCLE", "ELLIPSE"):
                    lineas.append([(v.x, v.y) for v in e.flattening(0.03 * (e.dxf.radius if e.dxftype() == "CIRCLE" else e.dxf.major_axis.magnitude))])
                elif e.dxftype() in ("SOLID", "TRACE"):
                    v = [(p.x, p.y) for p in e.wcs_vertices()]
                    lineas.append(v + v[:1])
                elif isinstance(e, Insert) and nivel < PROFUNDIDAD:
                    ver(e.virtual_entities(), nivel + 1)
                elif v := _vertices(e):
                    lineas.append(v)
            except Exception:  # una entidad dañada no impide ver el resto
                continue
    ver(doc.blocks[nombre], 0)
    puntos = [p for x in lineas for p in x]
    if not puntos:
        return "", " ".join(letras)[:20]
    x0, y0, x1, y1 = min(p[0] for p in puntos), min(p[1] for p in puntos), max(p[0] for p in puntos), max(p[1] for p in puntos)
    f = 100 / (max(x1 - x0, y1 - y0) or 1)
    dx, dy = (100 - (x1 - x0) * f) / 2, (100 - (y1 - y0) * f) / 2
    ruta, n = [], 0
    for x in lineas:
        n += len(x)
        if n > MAX_PUNTOS:
            break
        ruta.append("M" + "L".join(f"{(a - x0) * f + dx:.0f} {(y1 - b) * f + dy:.0f}" for a, b in x))
    return "".join(ruta), " ".join(letras)[:20]


def son_conductores(trazo: str) -> bool:
    """Las rayas de los conductores de una tubería: varias iguales y paralelas, y una que termina en el símbolo de tierra."""
    rayas = [[tuple(map(float, p.split())) for p in x.split("L")] for x in trazo.split("M")[1:]]
    if not 4 <= len(rayas) <= 12 or any(len(r) != 2 for r in rayas):
        return False
    vistas = sorted(((math.dist(a, b), a, b) for a, b in rayas), reverse=True)
    largo, a, b = vistas[0]
    if not largo:
        return False
    u = (b[0] - a[0]) / largo, (b[1] - a[1]) / largo
    cruces, conductores = [], 0
    for n, p, q in vistas:
        seno = abs((q[0] - p[0]) * u[1] - (q[1] - p[1]) * u[0]) / (n or 1)
        if n >= 0.65 * largo and seno < 0.12:
            conductores += 1
        elif n <= 0.6 * largo and (seno > 0.9 or n < 6):  # las más cortas se redondean mucho
            medio = (p[0] + q[0]) / 2 - a[0], (p[1] + q[1]) / 2 - a[1]
            cruces.append((n, medio[0] * u[0] + medio[1] * u[1]))
        else:
            return False
    # Las de la tierra se achican al alejarse, a un solo extremo.
    lugares = [x for _, x in cruces]
    return conductores >= 2 and len(cruces) >= 2 and lugares in (sorted(lugares), sorted(lugares, reverse=True)) and max(lugares) - min(lugares) < 0.4 * largo


def _centro(e: Insert, cache: bbox.Cache) -> tuple[float, float, float] | None:
    """Centro y lado mayor de lo que dibuja, sin contar letras ni atributos."""
    piezas = [v for v in e.virtual_entities() if v.dxftype() not in ("TEXT", "MTEXT", "ATTDEF")]
    c = bbox.extents(piezas, fast=True, cache=cache)
    if not c.has_data:
        c = bbox.extents([e], fast=True, cache=cache)
    return (c.center.x, c.center.y, max(c.size.x, c.size.y)) if c.has_data and math.isfinite(c.size.x + c.size.y) else None


def _tipo_por_nombre(nombre: str, electrica: bool) -> str | None:
    m = cargar()
    if propio := PROPIO.match(normalizar(nombre)):
        return propio[1].replace(" ", "-")
    tipo = m.simbolo(nombre)
    # "TV", "LAMPARA" o "COCINA" también son muebles: solo cuentan si están en una capa eléctrica.
    if tipo in ("luz", "luz-pared", "telecom", "salida-equipo", "ninguno") and not electrica and (m.bloque(nombre) or tipo != "telecom"):
        return None if m.bloque(nombre) or tipo == "ninguno" else tipo
    return tipo


def leer(doc: Drawing, archivo_id: str) -> LecturaElectrica:
    m, metros = cargar(), _escala(doc, None).valor
    if not metros:
        return LecturaElectrica(version=VERSION, planta=reconocer(doc, archivo_id), formas=[], simbolos=[])
    abrir_laminas(doc, metros, m)
    juntar_simbolos(doc, metros, m)
    rotulos = []  # (texto, x, y)
    cache, vistos, textos = bbox.Cache(), [], []  # (bloque, clave, x, y, tamaño, eléctrica, altura, id, circuito)
    dibujos: dict[str, tuple[str, str]] = {}
    quitar = []

    def ver(entidades, capa: str | None, nivel: int) -> None:
        for e in entidades:
            propia = e.dxf.get("layer", "0")
            efectiva = capa if capa is not None and propia == "0" else propia
            try:
                electrica = m.capa_electrica(efectiva)
                es_simbolo = False
                if e.dxftype() in ("TEXT", "MTEXT"):
                    c = bbox.extents([e], fast=True, cache=cache)
                    if c.has_data and (t := e.plain_text().strip()):
                        textos.append((t, c.extmin.x, c.extmin.y, c.extmax.y))
                        # "C-1" en una capa cualquiera puede ser una columna.
                        if (q := _rotulo(t)) and (electrica or "/" in q):
                            rotulos.append((q, c.center.x, c.center.y))
                elif e.dxftype() == "ACAD_TABLE":
                    ver(list(virtual_entities(e)), efectiva, nivel + 1)
                elif isinstance(e, Insert) and e.dxf.name in doc.blocks and len(vistos) < MAX_SIMBOLOS:
                    lugar = _centro(e, cache)
                    rotulos.extend((q, a.dxf.insert.x, a.dxf.insert.y) for a in e.attribs if a.dxf.tag.upper() not in DE_CIRCUITO and (q := _rotulo(a.dxf.text)))
                    if lugar and lugar[2] * metros > TAMANO_M[1]:
                        if nivel < PROFUNDIDAD:
                            ver([v for p in (e.multi_insert() if e.mcount > 1 else (e,)) for v in p.virtual_entities()], efectiva, nivel + 1)
                    elif lugar and lugar[2] * metros >= TAMANO_M[0]:
                        nombre = _nombre(e, doc)
                        tipo = _tipo_por_nombre(nombre, electrica)
                        if tipo or electrica or not m.bloque(nombre):
                            datos = {a.dxf.tag.upper(): a.dxf.text.strip() for a in e.attribs}
                            alto = next((v for k in ("ALTURA", "ALT", "H") if (v := _numero(datos.get(k)))), None)
                            vistos.append((e.dxf.name, nombre, *lugar, electrica, tipo, alto, datos.get("ID") if PROPIO.match(normalizar(nombre)) else None,
                                           next((v for k in DE_CIRCUITO if (v := datos.get(k))), None)))
                            es_simbolo = bool(tipo)
                if nivel == 0 and (electrica or es_simbolo):
                    quitar.append(e)
            except Exception:  # una entidad dañada no detiene la lectura
                continue
    ver(list(doc.modelspace()), None, 0)
    for e in quitar:  # los cuartos se buscan sin la instalación encima
        doc.modelspace().delete_entity(e)
    planta = reconocer(doc, archivo_id, metros, pistas=[(k, x, y) for t, x, y, _ in textos if (k := PISTAS.get(t.upper()))])

    def clave_de(bloque: str, nombre: str) -> str:
        if bloque not in dibujos:
            dibujos[bloque] = _dibujo(doc, bloque)
        return f"dibujo {hashlib.sha256(repr(dibujos[bloque]).encode()).hexdigest()[:12]}" if SIN_NOMBRE.search(nombre) else normalizar(nombre)
    grupos = defaultdict(list)
    for v in vistos:
        grupos[clave_de(v[0], v[1])].append(v)

    casas = _zonas(planta)
    afuera = lambda x, y: not any(a - 1 / metros <= x <= c + 1 / metros and b - 1 / metros <= y <= d + 1 / metros for a, b, c, d in casas)  # noqa: E731
    formas, simbolos = [], []
    for clave, vs in sorted(grupos.items(), key=lambda g: (not any(v[5] for v in g[1]), -len(g[1]))):
        tipo = next((v[6] for v in vs if v[6]), None)
        dichos = [t for v in vs if afuera(v[2], v[3]) and (t := _leyenda(v, textos))]
        segun, descripcion = ("nombre" if tipo else None), None
        alturas = {altura_de(t) for t in dichos}
        if dichos:
            descripcion = dichos[0]
            if not PROPIO.match(clave) and clave != normalizar(INTEMPERIE):  # la simbología del plano manda sobre un nombre de bloque
                # El medidor del pedestal que se dibuja al pie de la planta no dice en qué lugar de la casa va.
                pedestal = any("pedestal" in normalizar(t) and m.simbolo(t) == "ninguno" for t in dichos)
                tipo, segun = "ninguno" if pedestal else m.simbolo(descripcion), "simbología"
        if len(formas) >= MAX_FORMAS:
            break
        electrica = any(v[5] for v in vs)
        dibujo = dibujos[vs[0][0]]
        if tipo is None and son_conductores(dibujo[0]):
            tipo, segun = "ninguno", "dibujo"
        # El mismo símbolo con dos alturas en la simbología no dice cuál es la de cada uno.
        formas.append(Forma(clave=clave, tipo=tipo, segun=segun, descripcion=descripcion and descripcion[:200], electrica=electrica,
                            altura_m=next(iter(alturas)) if len(alturas) == 1 else None, letras=dibujo[1], trazo=dibujo[0]))
        simbolos += [Simbolo(forma=len(formas) - 1, x=round(v[2], 6), y=round(v[3], 6), altura_m=v[7], id=v[8], circuito=v[9]) for v in vs if not afuera(v[2], v[3]) or tipo == "medidor"]
    _alturas_escritas(simbolos, formas, textos, metros)
    _circuitos_escritos(simbolos, rotulos, metros)
    return LecturaElectrica(version=VERSION, planta=planta, formas=formas, simbolos=simbolos, luces_en_cuadro=_luces_en_cuadro(textos))


def _numero(texto: str | None) -> float | None:
    try:
        v = float((texto or "").replace(",", ".").lower().strip(" m"))
        return v if 0.05 <= v <= 6 else None
    except ValueError:
        return None


def _zonas(planta: Extraccion) -> list[tuple[float, float, float, float]]:
    """Lo que ocupan los cuartos de cada planta, en unidades del archivo."""
    zonas = []
    for n in planta.niveles:
        q = [p for r in planta.recintos if r.nivel_id == n.id for p in r.poligono]
        if q:
            f, (x0, y0) = n.metros_por_unidad.valor, n.origen_archivo
            xs, ys = [x / f + x0 for x, _ in q], [y / f + y0 for _, y in q]
            zonas.append((min(xs), min(ys), max(xs), max(ys)))
    return zonas


def _leyenda(v: tuple, textos: list) -> str | None:
    """Lo que dice la simbología a la derecha de un símbolo, si describe algo eléctrico."""
    _, _, x, y, lado, *_ = v
    fila = [(tx - x, t) for t, tx, y0, y1 in textos if 0 < tx - x < 25 * lado and y0 - lado * 0.4 <= y <= y1 + lado * 0.4 and len(t) >= 4]
    return next((" ".join(t.split()) for _, t in sorted(fila) if cargar().simbolo(t)), None)


def _alturas_escritas(simbolos: list[Simbolo], formas: list[Forma], textos: list, metros: float) -> None:
    """Un "1.8 mts S.N.P.T" escrito junto a un símbolo es su altura."""
    muro = [s for s in simbolos if (t := catalogo().tipos.get(formas[s.forma].tipo or "")) and t.muro]
    for t, x, y0, y1 in textos:
        if len(t) <= 30 and SOBRE_PISO.search(n := normalizar(t)) and (h := altura_de(n if n[:1] in "ah" else f"a {n}")):
            y = (y0 + y1) / 2
            cerca = min(muro, key=lambda s: math.dist((s.x, s.y), (x, y)), default=None)
            if cerca and cerca.altura_m is None and math.dist((cerca.x, cerca.y), (x, y)) * metros <= 0.8:
                cerca.altura_m = h


def _rotulo(texto: str) -> str | None:
    """"TA/ 1" y "T1-C1" son "TA/1" y "T1/1"; "C-1" es "1"."""
    if not (m := ROTULO.match(texto.strip().upper())):
        return None
    tablero = m[1] or m[2]
    return f"{tablero}/{int(m[3])}" if tablero else str(int(m[3]))


def _circuitos_escritos(simbolos: list[Simbolo], rotulos: list[tuple[str, float, float]], metros: float) -> None:
    """Cada rótulo es del símbolo más cercano. Si los símbolos traen el circuito como dato, los rótulos sobran."""
    if any(s.circuito for s in simbolos):
        return
    for q, x, y in rotulos:
        cerca = min(simbolos, key=lambda s: math.dist((s.x, s.y), (x, y)), default=None)
        if cerca and cerca.circuito is None and math.dist((cerca.x, cerca.y), (x, y)) * metros <= JUNTO_M:
            cerca.circuito = q


def _luces_en_cuadro(textos: list) -> int | None:
    """Las filas de luces de los cuadros de tableros. Un cuadro repetido en otra lámina cuenta una vez."""
    filas = {}
    for t, x, y0, y1 in textos:
        n = normalizar(t)
        if len(n) > 60 or not (m := FILA_LUCES.match(n)):
            continue
        alto, y = y1 - y0, (y0 + y1) / 2
        fila = sorted((tx, normalizar(s)) for s, tx, a, b in textos if a <= y <= b and abs(tx - x) < 120 * alto)
        antes, despues = [s for tx, s in fila if tx < x], [s for tx, s in fila if tx > x]
        numero = m[1] or (antes[-1] if antes and NUMERO.match(antes[-1]) else None)
        if numero and sum(any(c.isdigit() for c in s) for s in despues) >= 2:
            filas[numero, n, *despues] = len(re.split(r"[,y]", numero))
    return sum(filas.values()) or None


def leer_archivo(ruta: Path, archivo_id: str) -> LecturaElectrica:
    with abrir(ruta) as lectura:
        return leer(lectura.doc, archivo_id)
