"""La memoria de cálculo que pide el art. 32 del reglamento del CFIA, en Word para que el ingeniero la complete y la firme.

No calcula nada propio: muestra los resultados de la revisión y los pasos del mismo motor que los dio.
"""
from datetime import datetime, timedelta, timezone
from typing import BinaryIO

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from electricos import unidades
from electricos.calc.base import area_construida, con_supuestos
from electricos.calc.motor import BIEN, FIJOS, GENERALES, PLACA, SIN_CARGA, Motor, calcular, es_vivienda, minimo_del_tablero, ramas
from electricos.calc.reglas import NORMA, cargar
from electricos.diseno.asentar import SUPUESTA
from electricos.diseno.croquis import filas as filas_de_ubicacion
from electricos.diseno.cuadros import REVISAR, calibre, grupos, nombres, numero
from electricos.diseno.edificio import es_edificio, unidad_de
from electricos.extract.control import MARCA
from electricos.modelo import Proyecto, Tablero
from electricos.ubicacion import Ubicacion

ROJO = RGBColor(0xC0, 0x1A, 0x1A)
HORA = timezone(timedelta(hours=-6))  # Costa Rica no cambia de hora
CONDICIONES = {"material_conductor": ("Material de los circuitos", "{}"), "aislamiento": ("Aislamiento", "{}"), "canalizacion": ("Tubería", "{}"),
               "temperatura_ambiente_c": ("Temperatura ambiente", "{} °C"), "caida_maxima_pct": ("Caída de tensión máxima", "{} %"),
               "factor_potencia": ("Factor de potencia", "{}")}
EQUIPOS = {"paneles-solares": "paneles solares o baterías", "cargador-vehiculo": "cargador de vehículo", "generador": "generador o planta",
           "trifasico": "servicio trifásico", "piscina": "piscina o jacuzzi"}


class Desfasada(Exception):
    """Las reglas cambiaron desde que se aprobó: la memoria no coincidiría con el plano."""


def _v(r):
    return r.valor if r else None


def _es_numero(s: str) -> bool:
    return s.removesuffix("%").removesuffix("A").replace(" ", "").replace(",", "").isdigit()


def _articulo(r) -> str:
    return f"CFIA, art. {r.articulo}" if "CFIA" in r.norma else r.articulo or ""


class Hoja:
    """Lo mínimo sobre python-docx para que todo salga igual."""

    def __init__(self):
        self.doc = Document()
        s = self.doc.sections[0]
        s.page_width, s.page_height = Cm(21.59), Cm(27.94)
        s.left_margin = s.right_margin = Cm(1.9)
        s.top_margin, s.bottom_margin = Cm(2.2), Cm(1.8)
        for nombre, letra in (("Normal", 10), ("Title", 20), ("Heading 1", 14), ("Heading 2", 11.5)):
            e = self.doc.styles[nombre]
            e.font.name, e.font.size, e.font.color.rgb = "Calibri", Pt(letra), RGBColor(0x1A, 0x1A, 0x1A)
            fuentes = e.element.get_or_add_rPr().get_or_add_rFonts()
            for k in list(fuentes.attrib):  # los títulos traen la letra del tema y le ganan a la elegida
                if "Theme" in k:
                    del fuentes.attrib[k]
            for k in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
                fuentes.set(qn(k), "Calibri")
        self.doc.styles["Normal"].paragraph_format.space_after = Pt(5)
        self.doc.core_properties.author, self.doc.core_properties.language = "", "es-CR"
        cabeza = s.header.paragraphs[0]
        cabeza.alignment = AL.CENTER
        self._letra(cabeza.add_run(MARCA), 9, True, ROJO)
        pie = s.footer.paragraphs[0]
        pie.alignment = AL.CENTER
        for texto in ("Página ", "PAGE", " de ", "NUMPAGES"):
            self._campo(pie, texto) if texto.isupper() else pie.add_run(texto)

    @staticmethod
    def _letra(run, puntos: float, negrita: bool = False, color=None) -> None:
        run.font.size, run.bold = Pt(puntos), negrita
        if color is not None:
            run.font.color.rgb = color

    @staticmethod
    def _campo(parrafo, orden: str) -> None:
        for tipo in ("begin", None, "end"):
            run = parrafo.add_run()
            if tipo:
                x = OxmlElement("w:fldChar")
                x.set(qn("w:fldCharType"), tipo)
            else:
                x = OxmlElement("w:instrText")
                x.text = orden
            run._r.append(x)

    def titulo(self, s: str, nivel: int = 1) -> None:
        self.doc.add_heading(s, nivel)

    def parrafo(self, s: str, estilo: str | None = None) -> None:
        q = self.doc.add_paragraph(style=estilo)
        for i, parte in enumerate(s.split(REVISAR)):
            if i:
                self._letra(q.add_run(REVISAR), 10, True, ROJO)
            q.add_run(parte)

    def lista(self, cosas: list[str]) -> None:
        for s in cosas:
            self.parrafo(s, "List Bullet")

    def tabla(self, cabeza: list[str], filas: list[list[str]], anchos: list[float], letra: float = 8.5, derecha: bool = True) -> None:
        """`anchos` en centímetros. Las columnas con números van a la derecha."""
        t = self.doc.add_table(rows=0, cols=len(anchos), style="Table Grid")
        t.autofit = False
        for columna, ancho in zip(t.columns, anchos):
            columna.width = Cm(ancho)
        de_numeros = {i for i in range(1, len(anchos)) if cabeza and derecha and any(_es_numero(f[i]) for f in filas)}
        for k, fila in enumerate([cabeza, *filas] if cabeza else filas):
            r = t.add_row()
            r._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            if cabeza and k == 0:
                r._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
            for i, (celda, s) in enumerate(zip(r.cells, fila)):
                celda.width = Cm(anchos[i])
                q = celda.paragraphs[0]
                q.paragraph_format.space_after = Pt(1)
                titulo = cabeza and k == 0 or not cabeza and i == 0
                self._letra(q.add_run(s or "\u00a0"), letra, bool(titulo) or s == REVISAR, ROJO if s == REVISAR else None)
                if i in de_numeros:
                    q.alignment = AL.RIGHT
                if titulo:
                    fondo = OxmlElement("w:shd")
                    for a, b in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", "E9ECEF")):
                        fondo.set(qn(a), b)
                    celda._tc.get_or_add_tcPr().append(fondo)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)


def comprobar(p: Proyecto, condiciones) -> None:
    """El plano aprobado guarda sus resultados. Si hoy darían distinto, no se explica un número con otra cuenta.
    Lo que entonces no se calculaba no está guardado, y sale en REVISAR."""
    hoy, _ = calcular(p.requisitos.servicio, condiciones, p.tableros, p.circuitos)
    for antes, ahora in ((p.resultados.tableros, hoy.tableros), (p.resultados.circuitos, hoy.circuitos)):
        for id_, r in ahora.items():
            if id_ not in antes or any(
                    (v := getattr(antes[id_], k)) is not None and _v(x) != v.valor for k, x in r if k != "falla_arco"):
                raise Desfasada


def escribir(p: Proyecto, destino: BinaryIO, nombre: str, u: Ubicacion | None = None, aprobacion: dict | None = None) -> None:
    condiciones, supuestos = con_supuestos(p.requisitos.condiciones)
    comprobar(p, condiciones)
    m, h = Motor(p.requisitos.servicio, condiciones), Hoja()
    h.doc.core_properties.title = f"Memoria de cálculo eléctrico, {nombre}"
    h.doc.add_heading("Memoria de cálculo eléctrico", 0)
    _identificacion(h, p, nombre, u, aprobacion)
    _bases(h, p, condiciones, supuestos)
    _demanda(h, p, m)
    _circuitos(h, p, m)
    _alimentadores(h, p, m)
    _cortocircuito(h, p, m)
    _coordinacion(h, p)
    _pendientes(h, p)
    _reglas(h, p)
    h.doc.save(destino)


def _vivienda(p: Proyecto) -> str:
    n = len(unidades.apartamentos(p.recintos))
    return f"Edificio de {n} apartamentos" if n else p.requisitos.tipo_vivienda.capitalize()


def _tableros(p: Proyecto) -> list[tuple[Tablero, str]]:
    """Uno por cada grupo de tableros iguales, y cómo se llama el grupo."""
    return [(g[0], f"{'tablero' if len(g) == 1 else 'tableros iguales'} {nombres([t.id for t in g]).replace(' Y ', ' y ')}") for g in grupos(p, con_supuestos(p.requisitos.condiciones)[0])]


def _identificacion(h: Hoja, p: Proyecto, nombre: str, u: Ubicacion | None, aprobacion: dict | None) -> None:
    u = u or Ubicacion()
    filas = [["Proyecto", nombre], ["Propietario", u.propietario or ""], ["Cédula", u.cedula or ""]]
    filas += [[a.capitalize().replace("crtm05", "CRTM05"), b or ""] for a, b in filas_de_ubicacion(u)]
    filas += [["Diseño", f"Revisión {p.revision}" + (f", aprobada en el programa por {aprobacion['nombre']} el {aprobacion['cuando'].astimezone(HORA):%d/%m/%Y}" if aprobacion else "")],
              ["Documento generado", f"{datetime.now(HORA):%d/%m/%Y}"], ["Profesional responsable", u.profesional or ""], ["Carné del CFIA", u.carne or ""], ["Firma", ""]]
    h.tabla([], filas, [5, 12.7], 10)
    h.parrafo("Este documento es un borrador hecho por un programa a partir del diseño. Lo revisa, lo completa y lo firma el profesional responsable. "
              f"Donde dice {REVISAR} falta un dato o el programa no puede decidir.")


def supuesto_icc() -> int:
    return cargar().valor("poder-corte", "supuesta_a")


def _bases(h: Hoja, p: Proyecto, c, supuestos: list[str]) -> None:
    h.titulo("1. Bases del diseño")
    h.parrafo(f"Código Eléctrico de Costa Rica ({NORMA.edicion}) y Reglamento para el trámite de planos y la conexión de los servicios eléctricos del CFIA (2020).")
    area = area_construida(p, cargar().valor("carga-general", "excluidos"))
    filas = [["Tipo de vivienda", _vivienda(p), "Dato del proyecto"],
             ["Servicio", "Monofásico, 120/240 V, 3 hilos", "Alcance del programa"],
             ["Área construida", f"{numero(area, 1)} m²", "Medida en el plano, sin cochera ni espacios abiertos"]]
    for k, (titulo, forma) in CONDICIONES.items():
        v = getattr(c, k).valor
        v = numero(v, 2).rstrip("0").rstrip(",") if isinstance(v, float) else v[:1].upper() + v[1:]
        filas.append([titulo, forma.format(v), "Valor habitual, sin confirmar" if k in supuestos else "Dato del proyecto"])
    material, aislamiento = c.material_acometida.valor or c.material_conductor.valor, c.aislamiento_acometida.valor or c.aislamiento.valor
    filas.append(["Conductor de acometida y alimentadores", f"{material[:1].upper()}{material[1:]} {aislamiento}",
                  "Dato del proyecto" if not {"material_acometida", "aislamiento_acometida"} & set(supuestos) else "Valor habitual, sin confirmar"])
    icc = p.requisitos.servicio.corriente_cortocircuito_a.valor
    filas.append(["Cortocircuito en el punto de entrega", f"{numero(icc or supuesto_icc())} A", "Dato de la compañía eléctrica" if icc else "Supuesto. Lo confirma la compañía eléctrica"])
    if p.tableros[0].longitud_alimentador_m.origen == SUPUESTA:
        filas.append(["Longitud de la acometida", f"{numero(p.tableros[0].longitud_alimentador_m.valor)} m", "Supuesta. Si es otra, se recalcula la caída"])
    h.tabla(["Dato", "Valor", "De dónde sale"], filas, [6, 5.7, 6], derecha=False)


def _pct(x: float) -> str:
    return numero(x * 100, 1).removesuffix(",0") + " %"


def _demanda(h: Hoja, p: Proyecto, m: Motor) -> None:
    r, fp = m.r, m.cond.factor_potencia.valor
    h.titulo("2. Estudio de demanda de cargas")
    area, por_m2 = area_construida(p, r.valor("carga-general", "excluidos")), r.valor("carga-general", "va_por_m2")
    if es_edificio(p):
        de = unidad_de(p)
        filas = []
        for u in unidades.apartamentos(p.recintos):
            suya = area_construida(p.model_copy(update={"recintos": [x for x in p.recintos if de[x.id] == u]}), r.valor("carga-general", "excluidos"))
            filas.append([unidades.nombre(u), numero(suya, 1), numero(suya * por_m2)])
        h.tabla(["Vivienda", "Área (m²)", f"A {por_m2} VA/m² (VA)"], filas, [6, 4, 5])
        h.parrafo("La carga de las áreas comunes es la de sus luces y tomacorrientes, y se cuenta completa.")
    h.parrafo(("La carga de iluminación y tomacorrientes generales de cada apartamento es la de su área. " if es_edificio(p) else f"Carga de iluminación y tomacorrientes generales: {numero(area, 1)} m² × {por_m2} VA/m² = {numero(area * por_m2)} VA. ") +
              "Se reparte entre los circuitos de iluminación y de tomacorrientes generales. Los de cocina, lavandería, cocina eléctrica y calentador llevan "
              "como mínimo la carga que pide el art. 15 del reglamento.")
    suyos = ramas(p.tableros)
    if es_edificio(p):
        _conjunto(h, p, m)
    for t, nombre in _tableros(p):
        h.titulo(nombre[0].upper() + nombre[1:], 2)
        circuitos = [c for c in p.circuitos if c.tablero_id in suyos[t.id]]
        if len(suyos[t.id]) > 1:
            h.parrafo(f"Incluye los circuitos de {' y '.join(unidades.rotulo(i) for i in sorted(suyos[t.id] - {t.id}))}, que alimenta.")
        sale = p.resultados.tableros[t.id]
        if _v(sale.demanda_w) is None:
            h.parrafo(f"{REVISAR}. {sale.demanda_w.motivo}.")
            continue
        demandas, _ = m.demanda(circuitos)
        filas = []
        for c in circuitos:
            w = c.carga_w.valor
            propia = c.uso not in SIN_CARGA
            filas.append([c.id, c.descripcion, numero(w) if propia and w else "", _pct(demandas[c.id] / w) if propia and w else "",
                          numero(demandas[c.id]) if propia else "Prevista" if c.uso == "prevista" else "Ya contada", "".join(c.fases)])
        total = sum(c.carga_w.valor for c in circuitos if c.uso not in SIN_CARGA)
        demanda = sum(demandas.values())
        filas.append(["", "Total", numero(total), _pct(demanda / total) if total else "", numero(demanda), ""])
        h.tabla(["Circuito", "Descripción", "Conectada (W)", "Factor", "Demandada (W)", "Fase"], filas, [1.8, 6.3, 2.8, 2, 2.8, 2])
        h.lista(_reducciones(m, circuitos, demandas))
        por_fase = m.por_fase(circuitos, demandas)
        mayor = max(por_fase, key=por_fase.get)
        volts = p.requisitos.servicio.volts_fase_neutro
        h.parrafo(f"Demanda por fase: A {numero(por_fase['A'])} W, B {numero(por_fase['B'])} W. Manda la fase {mayor}: "
                  f"{numero(por_fase[mayor])} W ÷ ({volts} V × {numero(fp, 2)}) = {numero(_v(sale.corriente_a), 1)} A.")
        minimo = minimo_del_tablero(r, t)[1]
        razon = "el mínimo de la norma para una vivienda" if t.alimentado_por is None else "el mínimo que se usa por costumbre"
        h.parrafo(f"Protección: {numero(_v(sale.interruptor_a))} A, el interruptor normalizado que sigue a esa corriente, sin bajar de {minimo} A, que es {razon}.")


def _conjunto(h: Hoja, p: Proyecto, m: Motor) -> None:
    """La demanda del panel de medidores: la de todos juntos es menor que la suma de cada uno."""
    h.titulo("Panel de medidores", 2)
    t = p.tableros[0]
    sale = p.resultados.tableros[t.id]
    if _v(sale.demanda_w) is None:
        h.parrafo(f"{REVISAR}. {sale.demanda_w.motivo}.")
        return
    demandas, _ = m.demanda(p.circuitos)
    conexion, por_fase = m.cruces(p.circuitos, demandas)
    filas = []
    for x in (x for x in p.tableros if x.alimentado_por == t.id):
        u = unidades.de_tablero(x.id)
        suyos = [c for c in p.circuitos if unidades.de_circuito(c.id) == u]
        filas.append([x.id, unidades.nombre(u), numero(sum(c.carga_w.valor for c in suyos if c.uso not in SIN_CARGA)), numero(_v(p.resultados.tableros[x.id].demanda_w)),
                      numero(sum(demandas[c.id] for c in suyos)), conexion[u][0]])
    filas.append(["", "Total", numero(sum(c.carga_w.valor for c in p.circuitos if c.uso not in SIN_CARGA)), "", numero(sum(demandas.values())), ""])
    h.tabla(["Tablero", "Sirve a", "Conectada (W)", "Demanda solo (W)", "En el conjunto (W)", "Barra A en fase"], filas, [2, 4.2, 2.9, 3.1, 3.1, 2.4])
    h.lista(_reducciones(m, p.circuitos, demandas))
    mayor, volts, fp = max(por_fase, key=por_fase.get), p.requisitos.servicio.volts_fase_neutro, m.cond.factor_potencia.valor
    h.parrafo("Las barras de cada tablero se conectan a una u otra fase de la acometida para que queden parejas. "
              f"Demanda por fase: A {numero(por_fase['A'])} W, B {numero(por_fase['B'])} W. Manda la fase {mayor}: "
              f"{numero(por_fase[mayor])} W ÷ ({volts} V × {numero(fp, 2)}) = {numero(_v(sale.corriente_a), 1)} A.")
    h.parrafo(f"Protección principal: {numero(_v(sale.interruptor_a))} A. La compañía eléctrica define el punto de entrega y si hace falta un transformador.")


def _reducciones(m: Motor, circuitos, demandas) -> list[str]:
    """Las mismas reducciones que aplica `Motor.demanda`, con sus números."""
    comunes = [c for c in circuitos if unidades.de_circuito(c.id) == unidades.COMUN]
    circuitos = [c for c in circuitos if unidades.de_circuito(c.id) != unidades.COMUN or c.uso in PLACA]
    varios = len({unidades.de_circuito(c.id) for c in circuitos} - {None, unidades.COMUN}) > 1
    r, lista, usos = m.r, [], {c.uso for c in circuitos}

    def suma(cuales) -> float:
        return sum(c.carga_w.valor for c in circuitos if c.uso in cuales)
    if generales := suma(GENERALES):
        partes, desde = [], 0
        for hasta, f in r.valor("demanda-general", "tramos"):
            tramo = max(0, min(generales, hasta or generales) - desde)
            if tramo:
                partes.append(f"{numero(tramo)} W al {_pct(f)}")
            desde = hasta
        lista.append(f"Iluminación, tomacorrientes, cocina y lavandería, art. {r.por_id['demanda-general'].articulo}: {' + '.join(partes)} = "
                     f"{numero(sum(demandas[c.id] for c in circuitos if c.uso in GENERALES))} W.")
    if "cocina" in usos and varios:
        lista.append(f"{sum(c.uso == 'cocina' for c in circuitos)} cocinas eléctricas juntas, art. {r.por_id['demanda-cocinas-varias'].articulo}: {numero(suma(('cocina',)))} W conectados, "
                     f"{numero(sum(demandas[c.id] for c in circuitos if c.uso == 'cocina'))} W de demanda.")
    elif "cocina" in usos:
        lista.append(f"Cocina eléctrica, art. {r.por_id['demanda-cocina'].articulo}: {numero(suma(('cocina',)))} W conectados, "
                     f"{numero(sum(demandas[c.id] for c in circuitos if c.uso == 'cocina'))} W de demanda.")
    if "secadora" in usos and varios:
        lista.append(f"{sum(c.uso == 'secadora' for c in circuitos)} secadoras juntas, art. {r.por_id['demanda-secadoras-varias'].articulo}: "
                     f"{numero(sum(demandas[c.id] for c in circuitos if c.uso == 'secadora'))} W de demanda.")
    elif "secadora" in usos:
        lista.append(f"Secadora, art. {r.por_id['demanda-secadora'].articulo}: por su placa, sin bajar de {numero(r.valor('demanda-secadora', 'minimo_w'))} W.")
    if fijos := [c for c in circuitos if c.uso in FIJOS]:
        desde = r.valor("demanda-fijos", "desde")
        lista.append(f"Aparatos fijos, art. {r.por_id['demanda-fijos'].articulo}: {len(fijos)} en total" + (
            f", así que se suman al {_pct(r.valor('demanda-fijos', 'factor'))}." if len(fijos) >= desde else f". La reducción empieza con {desde}, así que se suman completos."))
    if any(c.uso in PLACA for c in circuitos):
        lista.append(f"Motores y climatización, art. {r.por_id['motores'].articulo}: completos, y el mayor al {_pct(r.valor('motores', 'factor'))}.")
    if comunes:
        lista.append("Áreas comunes: completas, sin reducción.")
    return lista


def _circuitos(h: Hoja, p: Proyecto, m: Motor) -> None:
    r, fp = m.r, m.cond.factor_potencia.valor
    h.titulo("3. Circuitos")
    h.parrafo("Corriente: I = W ÷ (V × FP). La de diseño agrega el margen de las cargas continuas "
              f"({_pct(r.valor('carga-continua', 'factor'))}) y de los motores ({_pct(r.valor('motores', 'factor'))}). "
              "El conductor soporta toda la protección, por su aislamiento a la temperatura del lugar y por los terminales.")
    h.parrafo("Caída de tensión: ΔV % = 2 × I × R × L ÷ V × 100, con la resistencia en corriente continua a 75 °C. Cada circuito va solo en su tubo.")
    for t, nombre in _tableros(p):
        circuitos = sorted((c for c in p.circuitos if c.tablero_id == t.id), key=lambda c: c.posiciones)
        if not circuitos:
            continue
        h.titulo(f"Corriente y protección, {nombre}", 2)
        filas, cables = [], []
        for c in circuitos:
            s, w = p.resultados.circuitos[c.id], c.carga_w.valor
            factor = r.valor("motores", "factor") if c.uso in PLACA else r.valor("carga-continua", "factor") if c.continua.valor else 1
            i = w / fp / c.volts if w and fp else None
            sin = "Sin cálculo" if c.uso == "bano" and not w else "Prevista" if c.uso == "prevista" else ""
            filas.append([c.id, c.descripcion, sin or numero(w), str(c.volts), "" if sin else numero(i, 2), "" if sin else _pct(factor),
                          "" if sin else numero(i and i * factor, 2), f"{len(c.fases)}P-{numero(_v(s.interruptor_a))} A" if _v(s.interruptor_a) else REVISAR])
            fase, a, x = _v(s.calibre_fase), _v(s.interruptor_a), m.ramal
            soporta = m.capacidad(x, fase, m.terminal(a)) if fase and a and not m._sin_tabla(x) else None
            cables.append([c.id, calibre(fase), calibre(_v(s.calibre_neutro)).capitalize() if _v(s.calibre_neutro) == "no lleva" else calibre(_v(s.calibre_neutro)),
                           calibre(_v(s.calibre_tierra)), numero(soporta, 1).removesuffix(",0") if soporta else REVISAR, _v(s.tubo) or REVISAR,
                           numero(c.longitud_m.valor, 1), "" if sin else numero(_v(s.caida_pct), 2), "Sí" if _v(s.fase_aumentada) else ""])
        h.tabla(["Circuito", "Descripción", "Carga (W)", "V", "I (A)", "Margen", "Diseño (A)", "Protección"], filas, [1.6, 5.6, 2, 1.2, 1.7, 1.6, 1.9, 2.1])
        h.titulo(f"Conductores y caída de tensión, {nombre}", 2)
        h.tabla(["Circuito", "Fases", "Neutro", "Tierra", "Soporta (A)", "Tubo", "L (m)", "Caída %", "Se aumentó"], cables, [1.6, 2.2, 2.4, 2.2, 2, 1.8, 1.7, 1.7, 2.1])
    h.parrafo("«Se aumentó»: el calibre creció para respetar la caída máxima, y la tierra creció en la misma proporción.")


def _nombre(t: Tablero) -> str:
    return f"Acometida a {unidades.rotulo(t.id)}" if t.alimentado_por is None else f"{unidades.rotulo(t.alimentado_por)} a {unidades.rotulo(t.id)}"


def _alimentadores(h: Hoja, p: Proyecto, m: Motor) -> None:
    h.titulo("4. Acometida y alimentadores")
    filas = []
    for t in p.tableros:
        s = p.resultados.tableros[t.id]
        filas.append([_nombre(t), numero(_v(s.corriente_a), 1), f"2P-{numero(_v(s.interruptor_a))} A" if _v(s.interruptor_a) else REVISAR, calibre(_v(s.calibre_fase)),
                      calibre(_v(s.calibre_neutro)), calibre(_v(s.calibre_tierra)), _v(s.tubo) or REVISAR, numero(t.longitud_alimentador_m.valor, 1), numero(_v(s.caida_pct), 2)])
    h.tabla(["Tramo", "I (A)", "Protección", "Fases", "Neutro", "Tierra", "Tubo", "L (m)", "Caída %"], filas, [3, 1.4, 2.2, 2.1, 2.1, 2.1, 1.7, 1.5, 1.6])
    v, a = m.r.por_id["servicio-vivienda"], next((_v(p.resultados.tableros[t.id].interruptor_a) for t in p.tableros if es_vivienda(t)), None)
    if a and v.parametros["desde_a"] <= a <= v.parametros["hasta_a"]:
        h.parrafo(f"El conductor principal de una vivienda puede dimensionarse al {_pct(v.parametros['factor'])} de su protección (art. {v.articulo}): "
                  f"{a} A × {numero(v.parametros['factor'], 2)} = {numero(a * v.parametros['factor'], 1)} A.")
    if (s := p.resultados.tableros[p.tableros[0].id]) and _v(s.calibre_tierra_equipos):
        h.parrafo(f"El interruptor principal va junto al medidor. De ahí al tablero va además una tierra de equipos {calibre(_v(s.calibre_tierra_equipos))}, dentro del tubo. "
                  "El neutro y la tierra se unen solo en ese interruptor.")
    h.parrafo("La tierra de la acometida es el conductor al electrodo y va fuera de su tubo. El tubo es el menor donde caben los conductores; "
              "la compañía eléctrica puede pedir uno mayor.")


def _cortocircuito(h: Hoja, p: Proyecto, m: Motor) -> None:
    h.titulo("5. Estudio de corrientes de cortocircuito")
    dado = p.requisitos.servicio.corriente_cortocircuito_a.valor
    disponible, v = dado or supuesto_icc(), p.requisitos.servicio.volts_fase_fase
    h.parrafo(f"Falla entre fases en cada tablero: Icc = V ÷ √(Zf² + Rc²), con Zf = V ÷ Icc de la compañía y Rc la resistencia de ida y vuelta de los conductores a "
              f"{m.r.valor('cortocircuito', 'ambiente_c')} °C. No se resta la reactancia del cable ni la impedancia del interruptor, así que el valor real es menor.")
    if not dado:
        h.parrafo(f"La corriente en el punto de entrega la da la compañía eléctrica. Mientras tanto se suponen {numero(disponible)} A, lo que soportan los interruptores de vivienda más "
                  "comunes. Si la compañía da un valor mayor, se escribe en «Equipos y datos eléctricos» y esta sección se recalcula.")
    ohmios, filas, sin_largo = {}, [], False
    for t in _en_orden(p.tableros):
        fase, metros, x = _v(p.resultados.tableros[t.id].calibre_fase), t.longitud_alimentador_m.valor, m.acometida
        propio = m.ohmios_en_frio(x, fase, metros) if fase and metros else 0.0  # sin longitud se usa la del punto anterior, que es mayor
        sin_largo = sin_largo or not propio
        ohmios[t.id] = ohmios.get(t.alimentado_por, 0.0) + propio
        filas.append([unidades.rotulo(t.id), calibre(fase), numero(metros, 1), numero(ohmios[t.id], 4) if propio else REVISAR,
                      numero(m.cortocircuito(disponible, ohmios[t.id]))])
    filas.insert(0, ["Punto de entrega", "", "", "", numero(disponible)])
    h.parrafo(f"Zf = {v} V ÷ {numero(disponible)} A = {numero(v / disponible, 4)} Ω.")
    h.tabla(["Lugar", "Conductor", "L (m)", "Rc acumulada (Ω)", "Icc (A)"], filas, [4, 3.6, 2.6, 4, 3.5])
    if sin_largo:
        h.parrafo("Donde falta la longitud no se resta nada: se usa la corriente del punto anterior, que es mayor.")
    h.parrafo("El poder de corte de cada interruptor debe ser igual o mayor que la corriente de su tablero (art. 110.9). El plano muestra en todos los tableros el valor del punto de "
              "entrega, que es el mayor. Cerca del transformador la falla entre fase y neutro puede superar a la de fases: "
              "se comprueba con el dato de la compañía.")


def _en_orden(tableros: list[Tablero]) -> list[Tablero]:
    """Cada tablero después del que lo alimenta."""
    lista: list[Tablero] = []
    while len(lista) < len(tableros):
        hechos = {t.id for t in lista}
        lista += [t for t in tableros if t.id not in hechos and (t.alimentado_por is None or t.alimentado_por in hechos)]
    return lista


def _coordinacion(h: Hoja, p: Proyecto) -> None:
    h.titulo("6. Coordinación de protecciones y selectividad")
    h.parrafo("Se compara la protección de cada tablero con la mayor de las que salen de él.")
    filas = []
    for t in [*(x for x in p.tableros if x.id == unidades.PANEL), *(x for x, _ in _tableros(p))]:
        arriba = _v(p.resultados.tableros[t.id].interruptor_a)
        abajo = [(f"Tablero {unidades.rotulo(x.id)}", _v(p.resultados.tableros[x.id].interruptor_a)) for x in p.tableros if x.alimentado_por == t.id]
        abajo += [(f"{c.id}, {c.descripcion}", _v(p.resultados.circuitos[c.id].interruptor_a)) for c in p.circuitos if c.tablero_id == t.id]
        if any(a is None for _, a in abajo):
            sin = ", ".join(n for n, a in abajo if a is None)
        else:
            sin = None
        nombre, a = max(((n, a) for n, a in abajo if a), key=lambda x: x[1], default=(REVISAR, None))
        filas.append([unidades.rotulo(t.id), f"{numero(arriba)} A" if arriba else REVISAR, nombre, f"{numero(a)} A" if a else REVISAR,
                      f"{REVISAR}: falta la protección de {sin}" if sin else REVISAR if not arriba or not a else
                      "Escalonada. Falta comparar las curvas" if arriba > a else f"{REVISAR}: no es mayor que la que protege"])
    h.tabla(["Tablero", "Protección", "La mayor que sale de él", "Protección", "Resultado"], filas, [1.8, 2.3, 5.4, 2.3, 5.9])
    h.parrafo("Que estén escalonadas no basta para que haya selectividad en un cortocircuito. Eso se comprueba con las curvas de tiempo y corriente de la marca que se instale.")


def _pendientes(h: Hoja, p: Proyecto) -> None:
    h.titulo("7. Comprobaciones y puntos por revisar")
    dice = {"cumple": "Cumple", "no_cumple": "NO CUMPLE", "revisar": "Por revisar"}
    reglas = cargar().por_id
    caidas = [v for v in p.validaciones if v.regla_id == "caida-tension"]
    otras = [v for v in p.validaciones if v.regla_id != "caida-tension"]
    h.tabla(["Artículo", "Qué se comprobó", "Resultado"],
            [list(x) for x in dict.fromkeys((_articulo(reglas[v.regla_id]), f"{reglas[v.regla_id].descripcion} {v.motivo}.", "Sin problemas" if v.resultado == "revisar" and v.motivo in BIEN else dice[v.resultado]) for v in otras)], [3.2, 12, 2.5])
    if pasados := [v.objeto_id for v in caidas if v.resultado == "no_cumple"]:
        h.parrafo(f"Pasan de la caída máxima: {', '.join(map(unidades.rotulo, pasados))}.")
    faltas: dict[str, list[str]] = {}
    vistos = {t.id for t, _ in _tableros(p)}
    repetidos = {c.id for c in p.circuitos if c.tablero_id not in vistos}
    for id_, r in (*p.resultados.tableros.items(), *((k, v) for k, v in p.resultados.circuitos.items() if k not in repetidos)):
        uso = next((c.uso for c in p.circuitos if c.id == id_), None)
        for _, x in r:
            if x and x.valor is None and uso not in ("bano", "prevista") and id_ not in faltas.setdefault(x.motivo, []):
                faltas[x.motivo].append(id_)
    lista = [f"{motivo}: {', '.join(map(unidades.rotulo, ids))}." for motivo, ids in faltas.items() if ids]
    if p.requisitos.fuera_de_alcance:
        lista.append(f"No lo calcula este programa: {', '.join(EQUIPOS.get(x, x) for x in p.requisitos.fuera_de_alcance)}.")
    if lista:
        h.titulo("Qué falta", 2)
        h.lista(lista)


def _reglas(h: Hoja, p: Proyecto) -> None:
    h.titulo("8. Reglas usadas")
    usadas = {k for x in (*p.resultados.tableros.values(), *p.resultados.circuitos.values()) for _, v in x if v for k in v.reglas}
    usadas |= {v.regla_id for v in p.validaciones} | {"carga-general", "cortocircuito", "coordinacion"}
    reglas = [r for r in cargar().por_id.values() if r.id in usadas]
    borrador = sum(r.estado != "aprobada" for r in reglas)
    if borrador:
        h.parrafo(f"{'Ninguna de las' if borrador == len(reglas) else f'{borrador} de las'} {len(reglas)} reglas"
                  f"{' está aprobada' if borrador == len(reglas) else ' no están aprobadas'} todavía por un ingeniero. Hay que comparar sus valores con el código antes de usar este documento.")
    h.tabla(["Artículo", "Regla", "Estado"], [[_articulo(r), r.descripcion, "Aprobada" if r.estado == "aprobada" else "Borrador"] for r in reglas], [4, 11.4, 2.3])
