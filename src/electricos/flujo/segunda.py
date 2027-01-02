"""La segunda mirada a los cuartos, dentro de la lectura del plano: el programa los encuentra y el asistente corrige lo que ve mal.

La persona recibe los cuartos ya corregidos y los aprueba como siempre. El asistente no recibe textos del plano, nombres ni archivos.
Dice qué corregir; las formas y las medidas las calcula el código. Si falla o tarda, los cuartos quedan como los encontró el programa.
"""
import base64
import json
import sys
import time
import urllib.error
from pathlib import Path
from typing import Literal

import psycopg
from pydantic import BaseModel, ValidationError
from shapely import Point, Polygon

from electricos import unidades
from electricos.config import Config
from electricos.extract.extraccion import Extraccion
from electricos.extract.mapeo import cargar
from electricos.extract.retrato import numerados
from electricos.flujo import pedidos, revisiones
from electricos.flujo.base import conectar
from electricos.modelo import Archivo, Dato, Procedencia, Proyecto, Recinto

ESPERA_S = 120  # por planta
EMPEZAR_ANTES_DE_S = 120  # pasado esto no se mira otra planta: el plano no puede quedarse esperando
POR_DIA = 60  # lecturas: cada una le cuesta dinero al dueño
DUDAS = ("nombre_sin_recinto",)  # avisos de la lectura que piden otra mirada
ORIGEN = "la segunda mirada de la IA"

INSTRUCCIONES = """Usted revisa los cuartos que un programa encontró en la planta de una vivienda en Costa Rica. Mire la imagen como lo haría un arquitecto y corrija solo lo que esté mal. Sus correcciones se aplican sin que nadie las revise una por una. No use herramientas.

La imagen trae las líneas del plano en gris, cada cuarto con un color y su número en un círculo, las puertas en rojo, las ventanas en azul y los pasos sin puerta en ocre. Los datos dicen qué sabe el programa de cada cuarto.

Busque:
- «nombrar»: un cuarto sin nombre, o con un nombre que no corresponde a lo que se ve. Guíese por los muebles, los sanitarios, el tamaño, las ventanas y por dónde se entra.
- «unir»: dos números que en realidad son un solo ambiente: un vestíbulo pequeño abierto a la sala, la ducha de un baño, un cuarto partido por un mueble. Una puerta entre los dos quiere decir que son distintos. Un pasillo de verdad no se une: se nombra.
- «quitar»: un número que no es un cuarto, sino una tabla, un detalle o un mueble.

Los «nombres_sin_cuarto» están escritos en el plano y el programa no supo a qué cuarto pertenecen.

No contradiga lo que dice «texto del plano» o «una persona». No señale gustos ni mejoras del diseño. Nombre los cuartos sin nombre cuando se entienda qué son. Si todo está bien, devuelva la lista vacía. Ponga seguridad «baja» si está adivinando.

Conteste solo con este JSON, sin nada antes ni después:
{"observaciones": [{"accion": "nombrar" | "unir" | "quitar", "cuarto": número, "con": número del otro cuarto al unir, "tipo": uno de los tipos permitidos, "seguridad": "alta" | "media" | "baja"}]}
En «unir», «tipo» es el del ambiente completo."""


class Observacion(BaseModel):
    accion: Literal["nombrar", "unir", "quitar"]
    cuarto: int
    con: int | None = None
    tipo: str | None = None
    seguridad: Literal["alta", "media", "baja"]


# --- Lo que se le cuenta y lo que contesta ---

def _firme(r: Recinto) -> bool:
    """Lo escrito en el plano no se discute."""
    return r.tipo.valor is not None and r.tipo.estado in ("detectado", "confirmado")


def dudosas(e: Extraccion) -> list[str]:
    """Las plantas donde el propio programa no quedó seguro."""
    duda = {r.nivel_id for r in e.recintos if not _firme(r)} | {a.nivel_id for a in e.avisos if a.codigo in DUDAS}
    return [n.id for n in e.niveles if n.id in duda and any(r.nivel_id == n.id for r in e.recintos)]


def describir(p: Proyecto, nivel_id: str, avisos=()) -> dict:
    son = numerados(p, nivel_id)
    numero, formas = {r.id: i for i, r in son.items()}, {i: Polygon(r.poligono) for i, r in son.items()}
    salida = []
    for i, r in son.items():
        x0, y0, x1, y1 = formas[i].bounds
        suyas = [a for a in p.aberturas if r.id in a.recintos]
        cerca = formas[i].buffer(0.35)
        salida.append({
            "cuarto": i, "tipo": r.tipo.valor or "sin nombre", "segun": "una persona" if r.tipo.estado == "confirmado" else r.tipo.origen,
            "area_m2": round(formas[i].area, 1), "mide_m": [round(x1 - x0, 1), round(y1 - y0, 1)],
            "muebles": [m.tipo for m in p.muebles if m.recinto_id == r.id], "ventanas": sum(a.tipo == "ventana" for a in suyas),
            "se_pasa_a": [{"por": "puerta" if a.tipo == "puerta" else "paso sin puerta", "cuarto": next((numero[x] for x in a.recintos if x != r.id and x in numero), "afuera o sin número")}
                          for a in suyas if a.tipo != "ventana"],
            "junto_a": [j for j, f in formas.items() if j != i and cerca.intersects(f)]})
    sueltos = [{"nombre": a.tipo, "cuarto_mas_cercano": min(formas, key=lambda i: formas[i].distance(Point(a.punto)))}
               for a in avisos if a.nivel_id == nivel_id and a.codigo == "nombre_sin_recinto" and a.punto]
    return {"cuartos": salida, "nombres_sin_cuarto": sueltos, "tipos_permitidos": revisiones.tipos()}


def entender(texto: str) -> list[Observacion]:
    """El JSON de la respuesta, aunque venga con algo alrededor. Una observación mal hecha no daña las demás."""
    if (i := texto.find("{")) < 0:
        raise ValueError("la respuesta no trae JSON")
    crudas = json.JSONDecoder().raw_decode(texto[i:])[0].get("observaciones")
    if not isinstance(crudas, list):
        raise ValueError("la respuesta no trae observaciones")
    buenas = []
    for x in crudas:
        try:
            buenas.append(Observacion.model_validate(x))
        except ValidationError:
            continue
    return buenas


# --- Corregir ---

def _dato(t: type, valor) -> Dato:
    return Dato[t](valor=valor, estado="propuesto", origen=ORIGEN)


def _con_tipo(r: Recinto, tipo: str) -> Recinto:
    return r.model_copy(update={"tipo": _dato(str, tipo), "exterior": _dato(bool, tipo in cargar().exteriores)})


def _juntar(a: Recinto, b: Recinto, tipo: str | None, otros: list[Recinto]) -> Recinto | None:
    """El ambiente completo. None si no son vecinos o si taparía otro cuarto."""
    try:
        [poligono] = revisiones.unir([Polygon(a.poligono), Polygon(b.poligono)])
        forma = revisiones.forma(poligono)
    except revisiones.CambioInvalido:
        return None
    if any(forma.intersection(q := Polygon(x.poligono)).area > revisiones.TRASLAPE_MAX * q.area for x in otros):
        return None
    junto = a.model_copy(update={"poligono": poligono, "procedencia": Procedencia(origen="propuesto", confianza=None, metodo=ORIGEN)})
    if _firme(a):
        return junto
    return _con_tipo(junto, tipo) if tipo else junto.model_copy(update={"tipo": b.tipo, "exterior": b.exterior}) if a.tipo.valor is None else junto


def corregir(e: Extraccion, p: Proyecto, nivel_id: str, observaciones: list[Observacion]) -> Extraccion:
    """Aplica lo que se puede. Lo que contradice el plano o es una adivinanza no se toca."""
    son, tipos = numerados(p, nivel_id), set(revisiones.tipos())
    casa = unidades.detectar(e.niveles, e.recintos, e.aberturas)
    cuartos = {r.id: r for r in e.recintos}
    ahora = {r.id: r.id for r in e.recintos}  # en qué cuarto quedó cada uno; None si se quitó
    tocados: set[str] = set()
    for o in sorted(observaciones, key=lambda o: (("quitar", "unir", "nombrar").index(o.accion), o.seguridad != "alta")):
        r, tipo = son.get(o.cuarto), o.tipo if o.tipo in tipos else None
        if r is None or o.seguridad == "baja" or ahora[r.id] is None:
            continue
        r = cuartos[ahora[r.id]]
        if o.accion == "nombrar":
            if tipo and not _firme(r) and r.id not in tocados:
                cuartos[r.id] = _con_tipo(r, tipo)
                tocados.add(r.id)
        elif o.accion == "quitar":  # donde hay una puerta o un mueble hay un cuarto
            if not _firme(r) and not any(a.tipo == "puerta" and r.id in a.recintos for a in e.aberturas) and not any(m.recinto_id == r.id for m in e.muebles):
                ahora[r.id] = None
                del cuartos[r.id]
        else:
            otro = son.get(o.con)
            if otro is None or ahora[otro.id] in (None, r.id):
                continue
            otro = cuartos[ahora[otro.id]]
            if casa.get(r.id) != casa.get(otro.id) or _firme(r) and _firme(otro) and r.tipo.valor != otro.tipo.valor:
                continue
            a, b = sorted((r, otro), key=lambda x: (not _firme(x), -Polygon(x.poligono).area))  # queda el primero
            if junto := _juntar(a, b, tipo, [x for x in cuartos.values() if x.nivel_id == nivel_id and x.id not in (a.id, b.id)]):
                cuartos[a.id] = junto
                del cuartos[b.id]
                ahora = {k: a.id if v == b.id else v for k, v in ahora.items()}
                tocados.add(a.id)
    aberturas = []
    for a in e.aberturas:
        quedan = list(dict.fromkeys(ahora[x] for x in a.recintos if ahora[x]))
        if quedan == a.recintos:
            aberturas.append(a)
        elif quedan and not (len(a.recintos) == 2 and len(quedan) == 1 and a.tipo == "vano"):  # el paso entre dos partes del mismo ambiente ya no existe
            aberturas.append(a.model_copy(update={"recintos": quedan}))
    hay = {r.tipo.valor for r in cuartos.values() if r.nivel_id == nivel_id}
    return e.model_copy(update={
        "recintos": list(cuartos.values()), "aberturas": aberturas,
        "muebles": [m if m.recinto_id is None or ahora[m.recinto_id] == m.recinto_id else m.model_copy(update={"recinto_id": ahora[m.recinto_id]}) for m in e.muebles],
        "avisos": [a for a in e.avisos if not (a.nivel_id == nivel_id and a.codigo == "nombre_sin_recinto" and a.tipo in hay)]})


# --- En la lectura del plano ---

def _proyecto(t: dict, e: Extraccion) -> Proyecto:
    """Solo lo que hace falta para dibujar y describir la planta."""
    return Proyecto(**revisiones.campos_nuevos("lectura") | {
        "archivos": [Archivo(id=str(t["archivo_id"]), rol="arquitectonico", formato=t["formato"], sha256=t["sha256"])],
        "niveles": e.niveles, "recintos": e.recintos, "aberturas": e.aberturas, "muebles": e.muebles})


def _preguntar(cfg: Config, p: Proyecto, nivel_id: str, avisos, original: Path, carpeta: Path) -> list[Observacion]:
    from electricos.flujo.trabajos import _aislado
    contrato, salida = carpeta / "lectura.json", carpeta / "planta.png"
    contrato.write_text(p.model_dump_json(), encoding="utf-8")
    _aislado(carpeta, "retratar", original, contrato, nivel_id, salida)
    imagen = base64.b64encode(salida.read_bytes()).decode()
    return entender(pedidos.conversar(cfg, [
        {"role": "system", "content": INSTRUCCIONES},
        {"role": "user", "content": [{"type": "text", "text": "Lo que sabe el programa:\n" + json.dumps(describir(p, nivel_id, avisos), ensure_ascii=False)},
                                     {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{imagen}"}}]}], ESPERA_S))


def _toca(con: psycopg.Connection, proyecto_id) -> bool:
    return (con.execute("SELECT uso FROM proyectos WHERE id = %s", [proyecto_id]).fetchone()["uso"] == "operacion"
            and con.execute("SELECT count(*) AS n FROM trabajos WHERE tipo = 'reconocer' AND creado > now() - interval '1 day'").fetchone()["n"] <= POR_DIA)


def revisar(cfg: Config, t: dict, e: Extraccion, original: Path, carpeta: Path) -> Extraccion:
    """Los cuartos con las correcciones del asistente, en las plantas donde el programa no quedó seguro."""
    if not cfg.hermes_url or not (plantas := dudosas(e)):
        return e
    with conectar(cfg.base_datos) as con:
        if not _toca(con, t["proyecto_id"]):
            return e
    return mirar(cfg, t, e, original, carpeta, plantas)


def mirar(cfg: Config, t: dict, e: Extraccion, original: Path, carpeta: Path, plantas: list[str]) -> Extraccion:
    empezo = time.monotonic()
    for nivel_id in plantas:
        if time.monotonic() - empezo > EMPEZAR_ANTES_DE_S:
            break
        try:
            p = _proyecto(t, e)
            vistas = _preguntar(cfg, p, nivel_id, e.avisos, original, carpeta)
            e = corregir(e, p, nivel_id, vistas)
            print(f"segunda mirada, trabajo {t['id']}: {[o.accion for o in vistas]}, {len(p.recintos)} cuartos, quedan {len(e.recintos)}", file=sys.stderr)
        except Exception as x:  # ni el plano ni la respuesta van al registro
            print(f"segunda mirada, trabajo {t['id']}: {type(x).__name__}{f' {x.code}' if isinstance(x, urllib.error.HTTPError) else ''}", file=sys.stderr)
    return e
