"""La segunda revisión de los cuartos. El programa los encuentra; el asistente mira el plano y señala lo que le parece mal.

Solo sugiere: el código comprueba cada sugerencia y una persona la acepta o la descarta. No recibe textos del plano, nombres ni archivos.
"""
import base64
import hashlib
import json
import sys
import tempfile
import threading
import time
import urllib.error
from pathlib import Path
from typing import Literal

import psycopg
from pydantic import BaseModel, Field, ValidationError
from shapely import Polygon

from electricos.config import Config
from electricos.extract.retrato import numerados
from electricos.flujo import pedidos, revisiones
from electricos.flujo.base import auditar, conectar
from electricos.ingest.lectura import sha256
from electricos.modelo import Proyecto, Recinto

HUERFANO_S = 900
POR_DIA = 60  # plantas por equipo de trabajo: cada una le cuesta dinero al dueño
MAX_SUGERENCIAS = 8  # por planta: más no ayuda a nadie
DUDAS = ("nombre_sin_recinto",)  # avisos de la lectura que piden otra mirada
DIVIDIR_DESDE_M2 = 3

INSTRUCCIONES = """Usted revisa los cuartos que un programa encontró en la planta de una vivienda en Costa Rica. Mire la imagen como lo haría un arquitecto y señale solo lo que esté mal. No use herramientas.

La imagen trae las líneas del plano en gris, cada cuarto con un color y su número en un círculo, las puertas en rojo, las ventanas en azul y los pasos sin puerta en ocre. Los datos dicen qué sabe el programa de cada cuarto.

Busque:
- «nombrar»: un cuarto sin nombre, o con un nombre que no corresponde a lo que se ve. Guíese por los muebles, los sanitarios, el tamaño, las ventanas y por dónde se entra.
- «unir»: dos números que en realidad son un solo ambiente: un vestíbulo pequeño abierto a la sala, la ducha de un baño, un cuarto partido por un mueble. Una puerta entre los dos quiere decir que son distintos. Un pasillo de verdad no se une: se nombra.
- «dividir»: un número que junta dos ambientes separados por un muro o una puerta.
- «quitar»: un número que no es un cuarto, sino una tabla, un detalle o un mueble.
- «falta»: un espacio cerrado de la casa, con muros alrededor, que quedó sin número.

No contradiga lo que dice «texto del plano» o «una persona». No señale gustos ni mejoras del diseño. Si todo está bien, devuelva la lista vacía: es lo más común. Ponga seguridad «baja» si está adivinando.

Conteste solo con este JSON, sin nada antes ni después:
{"observaciones": [{"accion": "nombrar" | "unir" | "dividir" | "quitar" | "falta", "cuarto": número, "con": número del otro cuarto al unir, "tipo": uno de los tipos permitidos, "motivo": "lo que se ve en el plano, en una oración corta, sin tecnicismos y sin mencionar números", "seguridad": "alta" | "media" | "baja"}]}
En «falta», «cuarto» es el vecino más cercano y el motivo dice dónde está. En «unir», «tipo» es el del ambiente completo."""


class Observacion(BaseModel):
    accion: Literal["nombrar", "unir", "dividir", "quitar", "falta"]
    cuarto: int
    con: int | None = None
    tipo: str | None = None
    motivo: str = Field(min_length=3)
    seguridad: Literal["alta", "media", "baja"]


# --- Lo que se le cuenta y lo que se le acepta ---

def _firme(r: Recinto) -> bool:
    """Lo escrito en el plano o dicho por una persona no se discute."""
    return r.tipo.valor is not None and r.tipo.estado in ("detectado", "confirmado")


def dudosas(p: Proyecto, avisos: list[dict], archivo_id: str) -> list[str]:
    """Las plantas donde el propio programa no quedó seguro."""
    con_aviso = {a["nivel_id"] for a in avisos if a["codigo"] in DUDAS}
    con_duda = {r.nivel_id for r in p.recintos if not _firme(r)} | con_aviso
    return [n.id for n in p.niveles if n.archivo_id == archivo_id and n.id in con_duda and any(r.nivel_id == n.id for r in p.recintos)]


def describir(p: Proyecto, nivel_id: str) -> dict:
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
    return {"cuartos": salida, "tipos_permitidos": revisiones.tipos()}


def _huella(r: Recinto) -> str:
    return hashlib.sha256(json.dumps([r.id, r.poligono, r.tipo.valor]).encode()).hexdigest()[:16]


def comprobar(p: Proyecto, nivel_id: str, observaciones: list[Observacion]) -> list[dict]:
    """Las que se pueden ofrecer. Lo que no se puede aplicar, contradice el plano o es una adivinanza se descarta."""
    son, tipos, salida, tocados = numerados(p, nivel_id), set(revisiones.tipos()), [], set()
    orden = ("quitar", "unir", "nombrar", "dividir", "falta")
    for o in sorted(observaciones, key=lambda o: (orden.index(o.accion), o.seguridad != "alta")):
        r, otro = son.get(o.cuarto), son.get(o.con) if o.accion == "unir" else None
        tipo = o.tipo if o.tipo in tipos else None
        if r is None or o.seguridad == "baja" or len(salida) >= MAX_SUGERENCIAS or o.accion != "falta" and tocados & {r.id, otro and otro.id}:
            continue
        suyos = [r]
        if o.accion == "nombrar":
            if tipo is None or tipo == r.tipo.valor or _firme(r):
                continue
        elif o.accion == "unir":
            if otro is None or otro is r or r.unidad.valor != otro.unidad.valor or _firme(r) and _firme(otro) and r.tipo.valor != otro.tipo.valor:
                continue
            try:
                revisiones.unir([Polygon(r.poligono), Polygon(otro.poligono)])
            except revisiones.CambioInvalido:
                continue
            suyos = sorted((r, otro), key=lambda x: (not _firme(x), -Polygon(x.poligono).area))  # queda el primero
            tipo = suyos[0].tipo.valor if _firme(suyos[0]) else tipo or suyos[0].tipo.valor or suyos[1].tipo.valor
        elif o.accion == "quitar":
            tipo = None
            if _firme(r):
                continue
        elif o.accion == "dividir":
            tipo = None
            if Polygon(r.poligono).area < DIVIDIR_DESDE_M2:
                continue
        if o.accion != "falta":
            tocados |= {x.id for x in suyos}
        salida.append({"id": len(salida) + 1, "accion": o.accion, "recintos": [x.id for x in suyos], "tipo": tipo,
                       "motivo": " ".join(o.motivo.split())[:220], "huellas": [_huella(x) for x in suyos]})
    return salida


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


# --- La web ---

def _hoy(con: psycopg.Connection, proyecto_id) -> int:
    return con.execute("SELECT count(*) AS n FROM segundas s JOIN proyectos p ON p.id = s.proyecto_id WHERE s.creado > now() - interval '1 day' "
                       "AND p.equipo_id = (SELECT equipo_id FROM proyectos WHERE id = %s)", [proyecto_id]).fetchone()["n"]


def encolar(con: psycopg.Connection, proyecto_id, revision_id: int, nivel_id: str, usuario_id=None) -> bool:
    """False si ya se pasó el límite del día. Una revisión en curso de lo que había antes se anula."""
    if _hoy(con, proyecto_id) >= POR_DIA:
        return False
    con.execute("UPDATE segundas SET estado = 'anulado', terminado = now() WHERE proyecto_id = %s AND nivel_id = %s AND estado IN ('pendiente', 'en_curso')", [proyecto_id, nivel_id])
    con.execute("INSERT INTO segundas (proyecto_id, revision_id, nivel_id, creado_por) VALUES (%s, %s, %s, %s)", [proyecto_id, revision_id, nivel_id, usuario_id])
    return True


def al_leer(con: psycopg.Connection, proyecto_id, archivo_id: str, r: dict, avisos: list[dict]) -> None:
    """Después de leer un plano, las plantas con dudas se revisan solas."""
    if con.execute("SELECT uso FROM proyectos WHERE id = %s", [proyecto_id]).fetchone()["uso"] != "operacion":
        return
    for nivel_id in dudosas(r["proyecto"], avisos, archivo_id):
        encolar(con, proyecto_id, r["id"], nivel_id)


def pedir(con: psycopg.Connection, proyecto_id, base: int, nivel_id: str, usuario_id) -> None:
    revisiones.bloquear(con, proyecto_id)
    r = revisiones.ultima(con, proyecto_id)
    if r is None or r["numero"] != base:
        raise revisiones.Desactualizada
    if not any(x.nivel_id == nivel_id for x in r["proyecto"].recintos):
        raise revisiones.CambioInvalido("Esa planta no tiene cuartos")
    if not encolar(con, proyecto_id, r["id"], nivel_id, usuario_id):
        raise revisiones.CambioInvalido(f"El equipo ya revisó {POR_DIA} plantas hoy")
    auditar(con, usuario_id, "segunda_revision_pedida", proyecto_id, numero=base)


def ver(con: psycopg.Connection, proyecto_id, r: dict) -> dict[str, dict]:
    """Por planta, la última revisión de los cuartos que están vigentes, con las sugerencias que todavía se pueden aplicar."""
    p: Proyecto = r["proyecto"]
    huellas = {x.id: _huella(x) for x in p.recintos}
    filas = con.execute("SELECT DISTINCT ON (nivel_id) id, revision_id, nivel_id, estado, sugerencias, descartadas FROM segundas "
                        "WHERE proyecto_id = %s AND estado <> 'anulado' ORDER BY nivel_id, creado DESC", [proyecto_id]).fetchall()
    # Al buscar los cuartos otra vez, lo que se dijo de la lectura anterior ya no vale.
    leidos = {f["archivo_id"]: f["ultima"] for f in con.execute(
        "SELECT archivo_id::text, max(id) AS ultima FROM revisiones WHERE proyecto_id = %s AND archivo_id IS NOT NULL GROUP BY archivo_id", [proyecto_id])}
    desde = {n.id: leidos.get(n.archivo_id, 0) for n in p.niveles}
    salida = {}
    for f in filas:
        if f["revision_id"] < desde.get(f["nivel_id"], float("inf")):
            continue
        salida[f["nivel_id"]] = {"id": f["id"], "estado": f["estado"], "sugerencias": [
            {k: s[k] for k in ("id", "accion", "recintos", "tipo", "motivo")} for s in f["sugerencias"]
            if s["id"] not in f["descartadas"] and [huellas.get(x) for x in s["recintos"]] == s["huellas"]]}
    return salida


def descartar(con: psycopg.Connection, proyecto_id, id_, sugerencia: int, usuario_id) -> None:
    con.execute("UPDATE segundas SET descartadas = array_append(descartadas, %s) WHERE id = %s AND proyecto_id = %s AND NOT %s = ANY(descartadas)",
                [sugerencia, id_, proyecto_id, sugerencia])
    auditar(con, usuario_id, "sugerencia_descartada", proyecto_id, segunda=str(id_), sugerencia=sugerencia)


# --- El worker ---

def tomar(con: psycopg.Connection) -> dict | None:
    con.execute("UPDATE segundas SET estado = 'fallido', terminado = now() WHERE estado = 'en_curso' AND tomado < now() - make_interval(secs => %s)", [HUERFANO_S])
    return con.execute("UPDATE segundas SET estado = 'en_curso', tomado = now() WHERE id = (SELECT id FROM segundas WHERE estado = 'pendiente' "
                       "ORDER BY creado FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING id, proyecto_id, revision_id, nivel_id").fetchone()


def _imagen(cfg: Config, p: Proyecto, contenido: str, nivel_id: str) -> bytes:
    from electricos.flujo.trabajos import ErrorDeTrabajo, _aislado
    n = next(x for x in p.niveles if x.id == nivel_id)
    a = next(x for x in p.archivos if x.id == n.archivo_id)
    with tempfile.TemporaryDirectory(prefix="electricos_") as carpeta:
        original, proyecto, salida = Path(carpeta) / f"original.{a.formato}", Path(carpeta) / "proyecto.json", Path(carpeta) / "planta.png"
        cfg.almacen.descargar(a.sha256, original)
        if sha256(original) != a.sha256:
            raise ErrorDeTrabajo("El archivo guardado no coincide con el original")
        proyecto.write_text(contenido, encoding="utf-8")
        _aislado(Path(carpeta), "retratar", original, proyecto, nivel_id, salida)
        return salida.read_bytes()


def _mirar(cfg: Config, p: Proyecto, contenido: str, nivel_id: str) -> list[dict]:
    imagen = base64.b64encode(_imagen(cfg, p, contenido, nivel_id)).decode()
    texto = pedidos.conversar(cfg, [
        {"role": "system", "content": INSTRUCCIONES},
        {"role": "user", "content": [{"type": "text", "text": "Lo que sabe el programa:\n" + json.dumps(describir(p, nivel_id), ensure_ascii=False)},
                                     {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{imagen}"}}]}])
    return comprobar(p, nivel_id, entender(texto))


def atender_una(cfg: Config) -> bool:
    with conectar(cfg.base_datos) as con:
        s = tomar(con)
        contenido = s and con.execute("SELECT contenido FROM revisiones WHERE id = %s", [s["revision_id"]]).fetchone()["contenido"]
    if s is None:
        return False
    estado, sugerencias = "fallido", []
    try:
        sugerencias = _mirar(cfg, Proyecto.desde_json(contenido), contenido, s["nivel_id"])
        estado = "listo"
    except Exception as e:  # ni el plano ni la respuesta van al registro
        print(f"segunda revisión {s['id']}: {type(e).__name__}{f' {e.code}' if isinstance(e, urllib.error.HTTPError) else ''}", file=sys.stderr)
    with conectar(cfg.base_datos) as con:
        con.execute("UPDATE segundas SET estado = %s, sugerencias = %s::jsonb, terminado = now() WHERE id = %s AND estado = 'en_curso'", [estado, json.dumps(sugerencias), s["id"]])
    return True


def atender(cfg: Config, pausa_s: float = 2) -> None:
    """En su propio hilo: no frena los planos ni los cambios pedidos."""
    def ciclo() -> None:
        while True:
            try:
                if atender_una(cfg):
                    continue
            except Exception as e:
                print(f"segundas: {type(e).__name__}", file=sys.stderr)
            time.sleep(pausa_s)
    if cfg.hermes_url:
        threading.Thread(target=ciclo, daemon=True, name="segundas").start()
