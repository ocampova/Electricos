"""Revisiones del proyecto y sus aprobaciones. Una revisión no se modifica: cada cambio crea otra."""
import hashlib
import json
import math
from typing import Literal

import psycopg
import shapely
from psycopg.types.json import Jsonb
from pydantic import Field
from shapely import LineString, Point, Polygon
from shapely.ops import split

from electricos import unidades
from electricos.calc.reglas import NORMA
from electricos.diseno.asentar import asentar
from electricos.extract.extraccion import Aviso, Extraccion
from electricos.extract.mapeo import cargar
from electricos.extract.medir import medir
from electricos.extract.planta import AREA, ESPESOR, recintos_de
from electricos.flujo.base import auditar
from electricos.modelo import (UNA_VIVIENDA, Abertura, Archivo, Condiciones, Dato, Id, Modelo, Positivo, Procedencia, Proporcion,
                               Proyecto, Punto, Recinto, Requisitos, Resultados, Servicio)

ETAPA = "recintos"
DISENO = "diseno"
TRASLAPE_MAX = 0.05


class CambioInvalido(ValueError):
    """El mensaje se muestra a la persona."""


class Desactualizada(Exception):
    """Alguien guardó una revisión más nueva."""


class NivelEditado(Modelo):
    id: Id
    nombre: str = Field(min_length=1, max_length=60, pattern=r"\S")
    escala_confirmada: bool


class RecintoEditado(Modelo):
    id: Id
    nivel_id: Id
    tipo: str | None = Field(max_length=40)
    exterior: bool | None
    poligono: list[Punto] = Field(min_length=3, max_length=300)
    unidad: str | None = Field(default=None, pattern=r"^([A-Z]|SC)$", description="El apartamento; SC es de todos. Si no viene, queda como estaba.")


class AberturaEditada(Modelo):
    id: Id
    nivel_id: Id
    tipo: Literal["puerta", "ventana", "vano"]
    extremos: tuple[Punto, Punto]


class Cambios(Modelo):
    """El estado completo de lo editable: lo que no viene se elimina."""

    base: int = Field(ge=1, description="Número de la revisión sobre la que se trabajó.")
    niveles: list[NivelEditado] = Field(min_length=1, max_length=20)
    recintos: list[RecintoEditado] = Field(max_length=500)
    aberturas: list[AberturaEditada] = Field(max_length=2000)


def tipos() -> list[str]:
    return [*cargar().recintos, "otro"]


def campos_nuevos(proyecto_id: str) -> dict:
    """Las partes del contrato que llenan las etapas siguientes: todo por confirmar."""
    def falta(t):
        return Dato[t](valor=None, estado="revisar", origen="sin definir")
    return dict(
        version_esquema="1.0.0", proyecto_id=proyecto_id, revision=1, revision_anterior=None,
        norma=NORMA,
        archivos=[], niveles=[], recintos=[], aberturas=[], muebles=[],
        requisitos=Requisitos(
            servicio=Servicio(volts_fase_neutro=120, volts_fase_fase=240, fases=1, hilos=3,
                              corriente_cortocircuito_a=falta(Positivo)),
            condiciones=Condiciones(material_conductor=falta(str), aislamiento=falta(str), temperatura_ambiente_c=falta(float),
                                    canalizacion=falta(str), caida_maxima_pct=falta(Positivo), factor_potencia=falta(Proporcion)),
            equipos=[], fuera_de_alcance=[]),
        dispositivos=[], tableros=[], circuitos=[], resultados=Resultados(tableros={}, circuitos={}), validaciones=[])


def campos_de(p: Proyecto) -> dict:
    return {k: getattr(p, k) for k in Proyecto.model_fields}


def _sin_unidades_vacias(datos: dict) -> dict:
    """Las casas aprobadas antes de que existieran los apartamentos siguen aprobadas."""
    for r in datos["recintos"]:
        if r["unidad"]["valor"] is None:
            del r["unidad"]
    return datos


def huella(p: Proyecto) -> str:
    """De lo que se aprueba en la etapa de recintos. Las etapas siguientes no la cambian."""
    datos = _sin_unidades_vacias(p.model_dump(mode="json", include={"archivos", "niveles", "recintos", "aberturas", "muebles"}))
    return hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def huella_diseno(p: Proyecto) -> str:
    """De todo lo que se dibuja en el plano eléctrico: cualquier cambio obliga a aprobar de nuevo."""
    datos = _sin_unidades_vacias(p.model_dump(mode="json", exclude={"version_esquema", "proyecto_id", "revision", "revision_anterior"}))
    return hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


SALIDAS = {ETAPA: "control", DISENO: "electrico"}  # el plano que genera cada aprobación
HUELLAS = {ETAPA: huella, DISENO: huella_diseno}


def ultima(con: psycopg.Connection, proyecto_id) -> dict | None:
    """La fila de la última revisión, con `proyecto` ya leído. None si no hay o si el proyecto se reinició."""
    fila = con.execute("SELECT id, numero, contenido, sha256, avisos, archivo_id, creada_por, creada FROM revisiones "
                       "WHERE proyecto_id = %s AND numero > (SELECT desde_revision FROM proyectos WHERE id = %s) "
                       "ORDER BY numero DESC LIMIT 1", [proyecto_id, proyecto_id]).fetchone()
    if fila:
        fila["proyecto"] = Proyecto.desde_json(fila.pop("contenido"))
    return fila


def guardar(con: psycopg.Connection, proyecto_id, campos: dict, anterior: dict | None, avisos: list[dict], **autor) -> dict:
    # Un proyecto reiniciado no tiene anterior, pero sus números siguen.
    numero = 1 + (anterior["numero"] if anterior else con.execute(
        "SELECT desde_revision FROM proyectos WHERE id = %s", [proyecto_id]).fetchone()["desde_revision"])
    campos = asentar({**campos, "norma": NORMA})
    p = Proyecto(**{**campos, "revision": numero, "revision_anterior": anterior and anterior["numero"]})
    contenido = p.model_dump_json()
    fila = con.execute(
        "INSERT INTO revisiones (proyecto_id, numero, contenido, sha256, avisos, archivo_id, creada_por, pedido_id, propuesta) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, numero, sha256",
        [proyecto_id, numero, contenido, hashlib.sha256(contenido.encode()).hexdigest(), Jsonb(avisos),
         autor.get("archivo_id"), autor.get("usuario_id"), autor.get("pedido_id"), autor.get("propuesta", False)]).fetchone()
    return {**fila, "proyecto": p}


def bloquear(con: psycopg.Connection, proyecto_id) -> None:
    con.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [str(proyecto_id)])


def quitar_archivos(con: psycopg.Connection, proyecto_id, archivos: list, usuario_id) -> None:
    """Saca esos planos del proyecto, con sus cuartos y la instalación. Los datos eléctricos se conservan."""
    con.execute("UPDATE archivos SET reemplazado = now() WHERE id = ANY(%s::uuid[])", [archivos])
    if (r := ultima(con, proyecto_id)) is None:
        return
    campos, fuera = campos_de(r["proyecto"]), {str(a) for a in archivos}
    if not any(a.id in fuera for a in campos["archivos"]):
        return
    campos["archivos"] = [a for a in campos["archivos"] if a.id not in fuera]
    if not campos["archivos"]:
        con.execute("UPDATE proyectos SET desde_revision = %s WHERE id = %s", [r["numero"], proyecto_id])
        return
    campos["niveles"] = [n for n in campos["niveles"] if n.archivo_id not in fuera]
    quedan = usados_ids(campos)
    for campo in ("recintos", "aberturas", "muebles"):
        campos[campo] = [x for x in campos[campo] if x.nivel_id in quedan]
    # La instalación es de toda la casa: con otro plano se propone otra vez.
    campos |= {k: v for k, v in campos_nuevos(str(proyecto_id)).items() if k in ("dispositivos", "tableros", "circuitos", "resultados", "validaciones")}
    _soltar_equipos(campos, {x.id for x in campos["recintos"]})
    guardar(con, proyecto_id, campos, r, [a for a in r["avisos"] if a["nivel_id"] in quedan], usuario_id=usuario_id)


def _de_cero(con: psycopg.Connection, proyecto_id) -> dict:
    """Un proyecto sin cuartos. Si se reinició, conserva los datos eléctricos que ya tenía."""
    campos = campos_nuevos(str(proyecto_id))
    if antes := con.execute("SELECT contenido FROM revisiones WHERE proyecto_id = %s ORDER BY numero DESC LIMIT 1", [proyecto_id]).fetchone():
        campos["requisitos"] = Proyecto.desde_json(antes["contenido"]).requisitos
        _soltar_equipos(campos, set())
    return campos


def agregar_extraccion(con: psycopg.Connection, proyecto_id, archivo: dict, e: Extraccion) -> dict | None:
    """Reemplaza los niveles de ese archivo. Los demás archivos quedan como estaban."""
    bloquear(con, proyecto_id)
    if con.execute("SELECT reemplazado FROM archivos WHERE id = %s", [archivo["id"]]).fetchone()["reemplazado"]:
        return None  # lo cambiaron por otro mientras se leía
    anterior = ultima(con, proyecto_id)
    campos = campos_de(anterior["proyecto"]) if anterior else _de_cero(con, proyecto_id)
    id_ = str(archivo["id"])
    viejos = {n.id for n in campos["niveles"] if n.archivo_id == id_}
    campos["archivos"] = [a for a in campos["archivos"] if a.id != id_] + [
        Archivo(id=id_, rol="arquitectonico", formato=archivo["formato"], sha256=archivo["sha256"])]
    campos["niveles"] = [n for n in campos["niveles"] if n.id not in viejos]
    usados, mapeo = {n.nombre for n in campos["niveles"]}, cargar()
    for n in e.niveles:
        nombre, k = n.nombre, 1
        while nombre in usados or (k == 1 and mapeo.altura(nombre) is None):
            nombre, k = f"Planta {k}", k + 1
        usados.add(nombre)
        campos["niveles"].append(n.model_copy(update={"nombre": nombre}))
    campos["niveles"] = mapeo.de_abajo_arriba(campos["niveles"])
    for campo in ("recintos", "aberturas", "muebles"):
        campos[campo] = [x for x in campos[campo] if x.nivel_id not in viejos] + getattr(e, campo)
    # Los ids se repiten al leer de nuevo: un equipo podría quedar en otro cuarto sin que nadie lo note.
    _soltar_equipos(campos, {x.id for x in campos["recintos"]} - {x.id for x in e.recintos})
    reconocer_unidades(campos)
    avisos = [a for a in (anterior["avisos"] if anterior else []) if a["nivel_id"] in usados_ids(campos) - {n.id for n in e.niveles} - viejos]
    return guardar(con, proyecto_id, campos, anterior, avisos + [a.model_dump(mode="json") for a in e.avisos], archivo_id=id_)


def reconocer_unidades(campos: dict) -> None:
    """A qué apartamento pertenece cada cuarto. Si una persona ya lo dijo, manda lo que dijo."""
    if any(r.unidad.origen == "persona" for r in campos["recintos"]):
        return
    son = unidades.detectar(campos["niveles"], campos["recintos"], campos["aberturas"])
    campos["recintos"] = [r if r.unidad.valor == son.get(r.id) else r.model_copy(update={"unidad": type(UNA_VIVIENDA)(
        valor=son[r.id], estado="detectado", origen="puertas entre cuartos") if r.id in son else UNA_VIVIENDA}) for r in campos["recintos"]]


def _unidad(r: RecintoEditado, antes: Recinto | None) -> Dato:
    if antes is None:  # un cuarto dividido sigue en el apartamento del que salió
        return type(UNA_VIVIENDA)(valor=r.unidad, estado="detectado", origen="marcado en la web") if r.unidad else UNA_VIVIENDA
    if "unidad" not in r.model_fields_set or r.unidad == antes.unidad.valor:
        return antes.unidad
    return type(UNA_VIVIENDA)(valor=r.unidad, estado="confirmado" if r.unidad else "revisar", origen="persona")


def _soltar_equipos(campos: dict, vigentes: set[str]) -> None:
    """Un equipo cuyo recinto ya no existe se conserva, sin ubicación."""
    r = campos["requisitos"]
    campos["requisitos"] = r.model_copy(update={"equipos": [
        x if x.recinto_id is None or x.recinto_id in vigentes else x.model_copy(update={"recinto_id": None}) for x in r.equipos]})


def usados_ids(campos: dict) -> set[str]:
    return {n.id for n in campos["niveles"]}


def _confirmado[T](t: type[T], valor, antes: Dato | None) -> Dato:
    """Conserva la procedencia si la persona no cambió el valor."""
    if antes is not None and antes.valor == valor:
        return antes
    if valor is None:
        return Dato[t](valor=None, estado="revisar", origen="sin definir")
    return Dato[t](valor=valor, estado="confirmado", origen="persona")


def forma(puntos: list[Punto]) -> Polygon:
    p = Polygon(puntos)
    if not p.is_valid or not AREA[0] * 0.5 <= p.area <= AREA[1] * 2:
        raise CambioInvalido("Un cuarto tiene lados que se cruzan o un tamaño imposible")
    return p


def _puntos(p: Polygon) -> list[Punto]:
    return [(round(x, 3), round(y, 3)) for x, y in p.exterior.coords[:-1]]


def unir(partes: list[Polygon]) -> list[list[Punto]]:
    """Junta dos recintos vecinos y absorbe el muro que los separaba."""
    m = ESPESOR[1] / 2 + 0.02
    junto = shapely.union_all(partes).buffer(m, join_style="mitre").buffer(-m, join_style="mitre")
    if not isinstance(junto, Polygon):
        raise CambioInvalido("Esos cuartos no son vecinos")
    return [_puntos(junto.simplify(0.02))]


def dividir(p: Polygon, corte: tuple[Punto, Punto]) -> list[list[Punto]]:
    (x0, y0), (x1, y1) = corte
    largo = math.dist(*corte)
    if largo < 0.05:
        raise CambioInvalido("Marque dos puntos separados")
    k = 500 / largo  # la línea se prolonga hasta cruzar todo el recinto
    linea = LineString([(x0 - (x1 - x0) * k, y0 - (y1 - y0) * k), (x1 + (x1 - x0) * k, y1 + (y1 - y0) * k)])
    # Solo cuenta el tramo que pasa entre los puntos marcados, por si el recinto tiene forma de L.
    medio = Point((x0 + x1) / 2, (y0 + y1) / 2)
    tramo = min(shapely.get_parts(linea.intersection(p)), key=lambda t: t.distance(medio), default=None)
    if not isinstance(tramo, LineString) or tramo.length < 0.05:
        raise CambioInvalido("La línea tiene que cruzar el cuarto de lado a lado")
    (a, b), e = tramo.coords, 1e-3 / tramo.length
    pasado = LineString([(a[0] - (b[0] - a[0]) * e, a[1] - (b[1] - a[1]) * e), (b[0] + (b[0] - a[0]) * e, b[1] + (b[1] - a[1]) * e)])
    partes = list(shapely.get_parts(split(p, pasado)))
    if len(partes) != 2 or min(g.area for g in partes) < AREA[0] * 0.5:
        raise CambioInvalido("La línea tiene que cruzar el cuarto de lado a lado")
    return [_puntos(g.simplify(0.001)) for g in partes]


def editar(p: Proyecto, c: Cambios) -> dict:
    """Los campos de una revisión nueva con los cambios de una persona."""
    campos = campos_de(p)
    niveles, recintos, aberturas = ({x.id: x for x in campos[k]} for k in ("niveles", "recintos", "aberturas"))
    conocidos = set(tipos())
    campos["niveles"] = []
    for n in c.niveles:
        if n.id not in niveles:
            raise CambioInvalido("Un nivel ya no existe")
        escala = niveles[n.id].metros_por_unidad
        if n.escala_confirmada and escala.valor is None:
            raise CambioInvalido("Falta indicar la escala")
        if n.escala_confirmada != (escala.estado == "confirmado"):
            escala = escala.model_copy(update={"estado": "confirmado" if n.escala_confirmada else "revisar"})
        campos["niveles"].append(niveles[n.id].model_copy(update={"nombre": n.nombre.strip(), "metros_por_unidad": escala}))
    vivos = usados_ids(campos)
    formas: dict[str, list[tuple[str, Polygon]]] = {n: [] for n in vivos}
    persona = Procedencia(origen="ingeniero", confianza=None, metodo="marcado en la web")
    campos["recintos"] = []
    for r in c.recintos:
        if r.nivel_id not in vivos:
            raise CambioInvalido("Un cuarto está en un nivel que ya no existe")
        antes = recintos.get(r.id)
        if r.tipo is not None and r.tipo not in conocidos and not (antes and antes.tipo.valor == r.tipo):
            raise CambioInvalido("Ese tipo de cuarto no existe")
        formas[r.nivel_id].append((r.id, forma(r.poligono)))
        poligono = [(round(x, 3), round(y, 3)) for x, y in r.poligono]
        campos["recintos"].append(Recinto(
            id=r.id, nivel_id=r.nivel_id, poligono=poligono, tipo=_confirmado(str, r.tipo, antes and antes.tipo),
            exterior=_confirmado(bool, r.exterior, antes and antes.exterior), unidad=_unidad(r, antes),
            procedencia=antes.procedencia if antes and antes.poligono == poligono else persona))
    campos["aberturas"] = []
    for a in c.aberturas:
        if a.nivel_id not in vivos:
            raise CambioInvalido("Una abertura está en un nivel que ya no existe")
        antes = aberturas.get(a.id)
        extremos = tuple((round(x, 3), round(y, 3)) for x, y in a.extremos)
        if not 0.2 <= Point(extremos[0]).distance(Point(extremos[1])) <= 15:
            raise CambioInvalido("Una puerta o ventana tiene un ancho imposible")
        igual = antes is not None and (antes.tipo, antes.extremos) == (a.tipo, extremos)
        campos["aberturas"].append(Abertura(
            id=a.id, nivel_id=a.nivel_id, tipo=a.tipo, extremos=extremos,
            recintos=recintos_de(*extremos, formas[a.nivel_id]), bisagra=antes.bisagra if igual else None,
            procedencia=antes.procedencia if igual else persona))
    campos["muebles"] = [
        m.model_copy(update={"recinto_id": next((i for i, f in formas[m.nivel_id]
                                                 if f.buffer(0.05).contains(Point(m.posicion))), None)})
        for m in campos["muebles"] if m.nivel_id in vivos]
    _soltar_equipos(campos, {r.id for r in c.recintos})
    return campos


def guardar_cambios(con: psycopg.Connection, proyecto_id, c: Cambios, usuario_id) -> dict:
    bloquear(con, proyecto_id)
    anterior = ultima(con, proyecto_id)
    if anterior is None or anterior["numero"] != c.base:
        raise Desactualizada
    campos = editar(anterior["proyecto"], c)
    campos["niveles"] = cargar().de_abajo_arriba(campos["niveles"])  # al nombrar una planta se sabe su lugar
    reconocer_unidades(campos)
    if campos == campos_de(anterior["proyecto"]):
        return anterior
    formas = [(r.nivel_id, Polygon(r.poligono)) for r in campos["recintos"]]

    def sigue(a: Aviso) -> bool:
        resuelto = a.punto and any(n == a.nivel_id and f.contains(Point(a.punto)) for n, f in formas)
        return a.nivel_id in usados_ids(campos) and not resuelto and not (a.codigo == "sin_recintos" and formas)
    avisos = [a for a in anterior["avisos"] if sigue(Aviso.model_validate_json(json.dumps(a)))]
    fila = guardar(con, proyecto_id, campos, anterior, avisos, usuario_id=usuario_id)
    auditar(con, usuario_id, "revision_guardada", proyecto_id, numero=fila["numero"], sha256=fila["sha256"])
    return fila


def pendientes(p: Proyecto) -> list[dict]:
    """Lo que impide aprobar los recintos."""
    lista = []

    def falta(codigo: str, nivel_id: str | None = None, *objetos: str) -> None:
        lista.append({"codigo": codigo, "nivel_id": nivel_id, "objetos": list(objetos)})
    edificio = unidades.apartamentos(p.recintos)
    for n in p.niveles:
        propios = [r for r in p.recintos if r.nivel_id == n.id]
        if n.metros_por_unidad.valor is None:
            falta("sin_escala", n.id)
            continue
        if n.metros_por_unidad.estado != "confirmado":
            falta("escala_sin_confirmar", n.id)
        if not propios:
            falta("sin_recintos", n.id)
            continue
        for r in propios:
            if r.tipo.valor is None:
                falta("sin_tipo", n.id, r.id)
            elif r.exterior.valor is None:
                falta("sin_exterior", n.id, r.id)
            elif edificio and r.unidad.valor is None:
                falta("sin_unidad", n.id, r.id)
        formas = [Polygon(r.poligono) for r in propios]
        for i, j in shapely.STRtree(formas).query(formas, predicate="intersects").T:
            if i < j and formas[i].intersection(formas[j]).area > TRASLAPE_MAX * min(formas[i].area, formas[j].area):
                falta("se_traslapan", n.id, propios[i].id, propios[j].id)
    return lista


def aprobacion(con: psycopg.Connection, proyecto_id, p: Proyecto, etapa: str = ETAPA) -> dict | None:
    """La aprobación que sigue valiendo para este contenido."""
    return con.execute("SELECT a.cuando, u.nombre, a.acierto FROM aprobaciones a JOIN usuarios u ON u.id = a.usuario_id "
                       "WHERE a.proyecto_id = %s AND a.etapa = %s AND a.huella = %s ORDER BY a.id DESC LIMIT 1",
                       [proyecto_id, etapa, HUELLAS[etapa](p)]).fetchone()


def _acierto(con: psycopg.Connection, p: Proyecto) -> dict:
    """Compara lo aprobado con lo que el programa reconoció solo en cada archivo."""
    encontrados = []
    for a in p.archivos:
        fila = con.execute("SELECT contenido FROM revisiones WHERE archivo_id = %s ORDER BY id DESC LIMIT 1", [a.id]).fetchone()
        auto = Proyecto.desde_json(fila["contenido"])
        # Un nivel que la persona quitó (un detalle, una planta repetida) no cuenta como error.
        niveles = {n.id for n in auto.niveles if n.archivo_id == a.id} & {n.id for n in p.niveles}
        encontrados += [r for r in auto.recintos if r.nivel_id in niveles]
    return medir(encontrados, p.recintos).model_dump()


def aprobar(con: psycopg.Connection, proyecto_id, sha256: str, usuario_id) -> None:
    registrar(con, proyecto_id, sha256, usuario_id, ETAPA, pendientes, _acierto)


def registrar(con: psycopg.Connection, proyecto_id, sha256: str, usuario_id, etapa: str, pendientes, acierto, **otros) -> None:
    """La persona ya demostró quién es. Aprueba exactamente lo que vio: la huella que envía."""
    bloquear(con, proyecto_id)
    r = ultima(con, proyecto_id)
    if r is None or r["sha256"] != sha256:
        raise Desactualizada
    if pendientes(r["proyecto"]):
        raise CambioInvalido("Todavía hay puntos por resolver")
    if aprobacion(con, proyecto_id, r["proyecto"], etapa):
        raise CambioInvalido("Ya está aprobado")
    con.execute(
        "INSERT INTO aprobaciones (proyecto_id, revision_id, etapa, huella, acierto, usuario_id) VALUES (%s, %s, %s, %s, %s, %s)",
        [proyecto_id, r["id"], etapa, HUELLAS[etapa](r["proyecto"]), Jsonb({**acierto(con, r["proyecto"]), **otros}), usuario_id])
    for a in {n.archivo_id for n in r["proyecto"].niveles}:
        con.execute("INSERT INTO trabajos (tipo, archivo_id, revision_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                    [SALIDAS[etapa], a, r["id"]])
    auditar(con, usuario_id, f"{etapa}_aprobado" if etapa == DISENO else "recintos_aprobados", proyecto_id, revision=r["numero"], sha256=sha256)
