"""Reporte de diagnóstico de un archivo: qué trae y qué tan aprovechable parece.

Solo describe. No corrige nada ni decide la escala: eso lo aprueba una persona en la etapa 2.
"""
import re
from collections import Counter
from pathlib import Path, PureWindowsPath
from typing import Literal

from ezdxf import units
from ezdxf.document import Drawing
from pydantic import Field

from electricos import __version__
from electricos.ingest import geometria as geo
from electricos.ingest.convertidor import ConversionFallida, ConversionNoDisponible, Convertidor
from electricos.ingest.dibujo import Dibujo, dibujar
from electricos.ingest.lectura import ArchivoIlegible, Lectura, abrir, sha256
from electricos.modelo import Modelo

UNIDADES = {units.MM: "mm", units.CM: "cm", units.M: "m", units.IN: "in", units.FT: "ft"}
# Umbrales provisionales: se ajustan con los planos reales, nunca con los reservados.
TAMANO_MUEBLE_M = 3.0
SEPARACION_PLANTAS_M = 2.0
PROPORCION_PLANTA = 0.05
MAX_ENTIDADES_GEOMETRIA = 150_000


class Capa(Modelo):
    nombre: str
    entidades: int
    visible: bool
    tipos: dict[str, int]


class Bloque(Modelo):
    nombre: str
    inserciones: int
    atributos: list[str]


class Xref(Modelo):
    nombre: str
    archivo: str


class Lamina(Modelo):
    nombre: str
    entidades: int
    ventanas: int


class Unidades(Modelo):
    declarada: str | None
    estimada: str | None = Field(description="Unidad en la que los arcos de puerta miden como puertas reales.")
    puertas_usadas: int
    proporcion: float
    estado: Literal["coincide", "contradice", "solo_declarada", "solo_estimada", "sin_datos"]


class Textos(Modelo):
    text: int
    mtext: int
    con_caracteres_danados: int


class Planta(Modelo):
    entidades: int
    ancho: float
    alto: float


class Explotados(Modelo):
    formas_repetidas: int
    grupos: int
    entidades: int
    puertas_sueltas: int


class Hallazgo(Modelo):
    codigo: str
    gravedad: Literal["bloquea", "atencion", "informa"]
    mensaje: str
    accion: str


class Diagnostico(Modelo):
    version_programa: str
    sha256: str
    formato: str
    estado: Literal["leido", "necesita_dxf", "ilegible"]
    version_dxf: str | None = None
    entidades: int = 0
    tipos: dict[str, int] = {}
    ancho: float | None = None
    alto: float | None = None
    unidades: Unidades | None = None
    capas: list[Capa] = []
    bloques: list[Bloque] = []
    xrefs: list[Xref] = []
    laminas: list[Lamina] = []
    textos: Textos | None = None
    plantas: list[Planta] = []
    explotados: Explotados | None = None
    calidad: Literal["alta", "media", "baja"]
    hallazgos: list[Hallazgo]


def _unidades(doc: Drawing) -> Unidades:
    declarada = UNIDADES.get(doc.header.get("$INSUNITS", 0))
    estimada, n, proporcion = geo.unidad_por_puertas(geo.radios_de_puerta(doc))
    if n < 2 or proporcion < 0.7:  # evidencia insuficiente
        estimada = None
    if declarada and estimada:
        estado = "coincide" if declarada == estimada else "contradice"
    else:
        estado = "solo_declarada" if declarada else "solo_estimada" if estimada else "sin_datos"
    return Unidades(declarada=declarada, estimada=estimada, puertas_usadas=n, proporcion=round(proporcion, 2),
                    estado=estado)


def _capas(doc: Drawing) -> list[Capa]:
    por_capa: dict[str, Counter] = {}
    nombres: dict[str, str] = {}
    for capa in doc.layers:
        nombres[capa.dxf.name.lower()] = capa.dxf.name
    for espacio in doc.layouts:
        for e in espacio:
            clave = e.dxf.layer.lower()
            nombres.setdefault(clave, e.dxf.layer)
            por_capa.setdefault(clave, Counter())[e.dxftype()] += 1
    salida = []
    for clave, nombre in nombres.items():
        tipos = por_capa.get(clave, Counter())
        capa = doc.layers.get(nombre) if doc.layers.has_entry(nombre) else None
        salida.append(Capa(nombre=nombre, entidades=tipos.total(), tipos=dict(tipos.most_common()),
                           visible=capa is None or not (capa.is_off() or capa.is_frozen())))
    return sorted(salida, key=lambda c: (-c.entidades, c.nombre))


def _bloques(doc: Drawing) -> tuple[list[Bloque], list[Xref]]:
    inserciones = Counter(e.dxf.name.lower() for espacio in doc.layouts for e in espacio.query("INSERT"))
    bloques, xrefs = [], []
    for b in doc.blocks:
        if b.block.is_xref or b.block.is_xref_overlay:
            # Solo el nombre del archivo: la carpeta puede llevar el nombre del cliente.
            ruta = b.block.dxf.get("xref_path", "")
            xrefs.append(Xref(nombre=b.name, archivo=PureWindowsPath(ruta).name))
        elif not b.is_any_layout and not re.match(r"\*[DT]|_", b.name):  # sin cotas, tablas ni flechas
            n = inserciones[b.name.lower()]
            if n or not b.name.startswith("*"):
                bloques.append(Bloque(nombre=b.name, inserciones=n, atributos=[a.dxf.tag for a in b.attdefs()]))
    return sorted(bloques, key=lambda b: (-b.inserciones, b.nombre)), xrefs


def _textos(doc: Drawing) -> Textos:
    msp = doc.modelspace()
    t, m = list(msp.query("TEXT")), list(msp.query("MTEXT"))
    contenidos = [e.dxf.text for e in t] + [e.text for e in m]
    danados = sum(bool(re.search("[\ufffd\ud800-\udfff]", s)) for s in contenidos)
    return Textos(text=len(t), mtext=len(m), con_caracteres_danados=danados)


def _hallazgos(d: Diagnostico, lectura: Lectura) -> list[Hallazgo]:
    h: list[Hallazgo] = []

    def agregar(codigo: str, gravedad: str, mensaje: str, accion: str) -> None:
        h.append(Hallazgo(codigo=codigo, gravedad=gravedad, mensaje=mensaje, accion=accion))

    if d.entidades == 0:
        agregar("modelo_vacio", "bloquea", "El espacio modelo está vacío.",
                "Revisar si el dibujo está en una lámina o en una referencia externa.")
    if d.xrefs:
        agregar("xrefs", "bloquea", f"Depende de {len(d.xrefs)} referencias externas que no están en el archivo.",
                "Unirlas en AutoCAD (BIND) y volver a exportar.")
    proxies = d.tipos.get("ACAD_PROXY_ENTITY", 0)
    if proxies:
        agregar("proxies", "atencion", f"Hay {proxies} objetos de otra aplicación que no se pueden leer.",
                "Exportar con EXPORTTOAUTOCAD.")
    if lectura.reparado:
        agregar("reparado", "atencion", "El archivo estaba dañado y se leyó en modo de recuperación.",
                "Comparar con el original antes de confiar en los datos.")
    if lectura.auditor.errors:
        agregar("errores_dxf", "atencion", f"Quedaron {len(lectura.auditor.errors)} errores sin reparar.",
                "Ejecutar AUDIT en AutoCAD y volver a exportar.")

    match d.unidades.estado:
        case "contradice":
            agregar("unidades", "atencion",
                    f"El archivo declara {d.unidades.declarada}, pero las puertas miden como si fuera "
                    f"{d.unidades.estimada}.", "Confirmar la escala.")
        case "sin_datos":
            agregar("unidades", "atencion", "No declara unidades y no hay puertas suficientes para estimarlas.",
                    "Indicar una medida conocida.")
        case "solo_estimada":
            agregar("unidades", "informa", f"No declara unidades; por las puertas parece {d.unidades.estimada}.",
                    "Confirmar la escala.")
        case "solo_declarada":
            agregar("unidades", "informa",
                    f"Declara {d.unidades.declarada}, sin puertas suficientes para comprobarlo.",
                    "Confirmar la escala.")

    total = sum(c.entidades for c in d.capas) or 1
    capa_principal = d.capas[0] if d.capas else None
    if capa_principal and d.entidades >= 20 and capa_principal.entidades / total > 0.8:
        agregar("una_capa", "atencion",
                f"El {capa_principal.entidades / total:.0%} de las entidades está en la capa «{capa_principal.nombre}».",
                "Las capas no servirán para distinguir muros, puertas y muebles.")
    if d.explotados is None:
        agregar("muy_grande", "atencion", "Demasiadas entidades para analizar grupos y bloques explotados.",
                "Limpiar el archivo con PURGE y OVERKILL.")
    elif d.explotados.grupos:
        agregar("explotados", "atencion",
                f"Posibles bloques explotados: {d.explotados.grupos} grupos sueltos con "
                f"{d.explotados.formas_repetidas} formas repetidas.",
                "Se intentará reconocerlos por su forma, con menor confianza.")
    if d.textos.text + d.textos.mtext == 0 and d.entidades:
        agregar("sin_textos", "atencion", "No hay textos en el modelo.", "Habrá que nombrar los recintos a mano.")
    if d.textos.con_caracteres_danados:
        agregar("caracteres", "informa", f"{d.textos.con_caracteres_danados} textos tienen caracteres dañados.",
                "Revisar tildes y eñes.")
    if len(d.plantas) > 1:
        agregar("varias_plantas", "informa", f"Hay {len(d.plantas)} dibujos separados en el modelo.",
                "Indicar cuáles son los niveles por diseñar.")
    return h


def _calidad(hallazgos: list[Hallazgo]) -> str:
    gravedades = {h.gravedad for h in hallazgos}
    return "baja" if "bloquea" in gravedades else "media" if "atencion" in gravedades else "alta"


def _describir(d: Diagnostico, lectura: Lectura) -> Dibujo | None:
    doc = lectura.doc
    msp = doc.modelspace()
    d.version_dxf = doc.acad_release
    d.entidades = len(msp)
    d.tipos = dict(Counter(e.dxftype() for e in msp).most_common())
    d.unidades = _unidades(doc)
    d.capas = _capas(doc)
    d.bloques, d.xrefs = _bloques(doc)
    d.laminas = [Lamina(nombre=p.name, entidades=len(p),
                        ventanas=sum(v.dxf.get("id", 0) != 1 for v in p.query("VIEWPORT")))
                 for p in doc.layouts if not p.is_modelspace]
    d.textos = _textos(doc)
    dibujo = None
    if d.entidades <= MAX_ENTIDADES_GEOMETRIA:
        con_caja = geo.cajas(msp)
        d.explotados = Explotados(formas_repetidas=0, grupos=0, entidades=0, puertas_sueltas=0)
        if con_caja:
            solo_cajas = [c for _, c in con_caja]
            x0, y0, x1, y1 = geo.union(solo_cajas)
            d.ancho, d.alto = round(x1 - x0, 4), round(y1 - y0, 4)
            unidad = d.unidades.estimada or d.unidades.declarada
            # Sin unidad conocida se usa una proporción del dibujo.
            metro = 1 / geo.METROS_POR_UNIDAD[unidad] if unidad else max(d.ancho, d.alto) / 30
            grupos = geo.agrupar(solo_cajas, SEPARACION_PLANTAS_M * metro)
            marcas = {"plantas": []}
            for g in sorted(grupos, key=len, reverse=True):
                if len(g) >= PROPORCION_PLANTA * len(solo_cajas):
                    a0, b0, a1, b1 = caja = geo.union(solo_cajas[i] for i in g)
                    marcas["plantas"].append(caja)
                    d.plantas.append(Planta(entidades=len(g), ancho=round(a1 - a0, 4), alto=round(b1 - b0, 4)))
            repetidos = geo.grupos_repetidos(con_caja, TAMANO_MUEBLE_M * metro)
            sueltas = [e.dxf.radius for e in msp.query("ARC") if geo.es_abatimiento(e)]
            d.explotados = Explotados(formas_repetidas=len(repetidos), grupos=sum(len(c) for _, c in repetidos),
                                      entidades=sum(n * len(c) for n, c in repetidos),
                                      puertas_sueltas=geo.unidad_por_puertas(sueltas)[1])
            marcas["explotados"] = [c for _, lugares in repetidos for c in lugares]
            marcas["unidades"] = geo.cajas_de_puertas(doc, con_caja)
            dibujo = dibujar(doc, (x0, y0, x1, y1), marcas)
    d.hallazgos = _hallazgos(d, lectura)
    d.calidad = _calidad(d.hallazgos)
    return dibujo


def diagnosticar(ruta: Path, convertidor: Convertidor | None = None) -> Diagnostico:
    return analizar(ruta, convertidor)[0]


def analizar(ruta: Path, convertidor: Convertidor | None = None) -> tuple[Diagnostico, Dibujo | None]:
    """Nunca falla por el contenido del archivo: si no se puede leer, el reporte lo dice."""
    ruta = Path(ruta)
    d = Diagnostico(version_programa=__version__, sha256=sha256(ruta), formato=ruta.suffix.lower().lstrip("."),
                    estado="leido", calidad="baja", hallazgos=[])
    dibujo = None
    try:
        with abrir(ruta, convertidor) as lectura:
            dibujo = _describir(d, lectura)
    except ConversionNoDisponible:
        d.estado = "necesita_dxf"
        d.hallazgos = [Hallazgo(codigo="dwg_sin_convertidor", gravedad="bloquea",
                                mensaje="Todavía no se pueden convertir archivos DWG.",
                                accion="Exportar a DXF desde AutoCAD (DXFOUT) y subirlo.")]
    except ConversionFallida:
        d.estado = "necesita_dxf"
        d.hallazgos = [Hallazgo(codigo="conversion_fallida", gravedad="bloquea",
                                mensaje="La conversión del DWG falló.",
                                accion="Exportar a DXF desde AutoCAD (DXFOUT) y subirlo.")]
    except ArchivoIlegible as e:
        d.estado = "ilegible"
        d.hallazgos = [Hallazgo(codigo="ilegible", gravedad="bloquea", mensaje=str(e),
                                accion="Abrirlo en AutoCAD, ejecutar RECOVER y volver a exportar.")]
    return d, dibujo
