"""La mirada del asistente a un plano eléctrico ya hecho, dentro de su lectura: nombra los cuartos, reconoce los símbolos que faltan y anota costumbres.

No recibe textos del plano, nombres ni archivos. Si falla, queda lo que leyó el programa y la página pregunta por los símbolos como antes.
"""
import base64
import io
import json
import sys
import urllib.error
from collections import Counter
from pathlib import Path
from typing import Literal

import psycopg
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, ValidationError

from electricos.config import Config
from electricos.diseno.catalogo import catalogo
from electricos.diseno.historico import _copias, _dispositivo, _paredes, _ubicar, por_reconocer
from electricos.extract.electrico import Forma, LecturaElectrica
from electricos.extract.extraccion import Extraccion
from electricos.flujo import pedidos, segunda
from electricos.flujo.base import conectar

POR_DIA = 40  # lecturas: cada una le cuesta dinero al dueño
MAX_PLANTAS = 2
MAX_SIMBOLOS = 20
MAX_COSTUMBRES, LARGO = 8, 180
LADO = 150  # de cada símbolo en la hoja

INSTRUCCIONES = """Usted es un electricista con mucha experiencia en viviendas de Costa Rica. Mira un plano eléctrico que una oficina ya hizo, para aprender cómo trabaja esa oficina. Nadie le va a contestar: no haga preguntas ni use herramientas.

Cada imagen de planta trae el plano en gris y los símbolos que el programa encontró: tomacorrientes en rojo, luces en ocre, apagadores en azul, equipos en morado, tableros en negro y lo demás en verde, cada uno con su id. Los datos dicen qué es cada id y en qué cuarto está. Los que empiezan por X no se reconocieron: la última imagen los dibuja en grande.

1. Símbolos: diga qué es cada X por su dibujo y por dónde está. Use «ninguno» si no es un aparato eléctrico: una flecha, un norte, una marca de tubería, un mueble. Ponga seguridad «baja» si está adivinando.
2. Costumbres: escriba cómo ubica las cosas esta oficina, hasta 8 frases cortas que le sirvan a otro electricista para hacer una casa nueva igual. Diga el cuarto, el aparato y su lugar respecto a muebles, puertas o paredes. Ejemplo: «En los dormitorios, un tomacorriente a cada lado de la cama». Escriba solo lo que se ve con claridad en este plano. No escriba cantidades por circuito, calibres, alturas, protecciones, ids, medidas de esta casa ni consejos suyos. Si no hay nada claro, deje la lista vacía.

Conteste solo con este JSON, sin nada antes ni después:
{"simbolos": [{"id": "X1", "tipo": uno de los tipos permitidos o "ninguno", "seguridad": "alta" | "media" | "baja"}], "costumbres": ["..."]}"""


class Visto(BaseModel):
    id: str
    tipo: str
    seguridad: Literal["alta", "media", "baja"]


def entender(texto: str) -> tuple[list[Visto], list[str]]:
    if (i := texto.find("{")) < 0:
        raise ValueError("la respuesta no trae JSON")
    crudo = json.JSONDecoder().raw_decode(texto[i:])[0]
    if not isinstance(crudo.get("simbolos"), list):
        raise ValueError("la respuesta no trae símbolos")
    vistos = []
    for x in crudo["simbolos"]:
        try:
            vistos.append(Visto.model_validate(x))
        except ValidationError:
            continue
    frases = [" ".join(x.split()) for x in crudo.get("costumbres") or [] if isinstance(x, str)]
    return vistos, [x for x in dict.fromkeys(frases) if 10 <= len(x) <= LARGO][:MAX_COSTUMBRES]


def hoja(formas: list[Forma]) -> bytes:
    """Los símbolos sin reconocer, en grande y con su id."""
    columnas = min(5, len(formas))
    imagen = Image.new("RGB", (columnas * LADO, -(-len(formas) // columnas) * (LADO + 24)), "white")
    g, letra = ImageDraw.Draw(imagen), ImageFont.load_default(size=18)
    for i, f in enumerate(formas):
        x, y = i % columnas * LADO, i // columnas * (LADO + 24)
        g.text((x + LADO / 2, y + 12), f"X{i + 1}", fill="#1b7a3d", font=letra, anchor="mm")
        for linea in f.trazo.split("M")[1:]:
            v = [tuple(map(float, q.split())) for q in linea.split("L")]
            g.line([(x + 15 + a * 1.2, y + 27 + b * 1.2) for a, b in v], fill="black", width=2)
    imagen.save(salida := io.BytesIO(), "PNG", optimize=True)
    return salida.getvalue()


def _imagen(datos: bytes) -> dict:
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(datos).decode()}}


def nombrar_cuartos(cfg: Config, t: dict, planta: Extraccion, original: Path, carpeta: Path) -> Extraccion:
    """Los cuartos con la segunda mirada. Una planta repetida en otra lámina no se mira dos veces."""
    con_cuartos = [n for n in planta.niveles if any(r.nivel_id == n.id for r in planta.recintos)]
    copias = _copias(con_cuartos, planta.recintos)
    for nivel_id in [k for k in segunda.dudosas(planta) if k not in copias][:MAX_PLANTAS]:
        nueva = segunda.mirar(cfg, t, planta, original, carpeta, [nivel_id])
        # Si al corregir una lámina deja de parecerse a su copia, la casa se contaría dos veces.
        if _copias(con_cuartos, nueva.recintos).keys() >= copias.keys():
            planta = nueva
    return planta


def _mirar(cfg: Config, t: dict, l: LecturaElectrica, original: Path, carpeta: Path) -> LecturaElectrica:
    from electricos.flujo.trabajos import _aislado
    e, tipos = l.planta, [f.tipo for f in l.formas]
    niveles = [n for n in e.niveles if n.metros_por_unidad.valor and any(r.nivel_id == n.id for r in e.recintos)]
    copias, faltan = _copias(niveles, e.recintos), por_reconocer(l, tipos)[:MAX_SIMBOLOS]
    ubicar = lambda cuales: _ubicar(l, cuales, niveles, e.recintos, _paredes(e.recintos, e.aberturas), copias)  # noqa: E731
    puestos = [(f"D{i}", x) for i, x in enumerate(ubicar(tipos), 1)] if niveles else []
    for k, i in enumerate(faltan, 1):  # para saber dónde están, se ubican como si fueran una luz: donde los dibujaron
        puestos += [(f"X{k}-{j}", x) for j, x in enumerate(ubicar(["luz" if i == j else None for j in range(len(tipos))]), 1)] if niveles else []
    if not puestos and not faltan:
        return l
    cuartos = {r.id: r.tipo.valor or "sin nombre" for r in e.recintos}
    nombres = {k: x.nombre for k, x in catalogo().tipos.items()}
    datos = [{"id": id_, "que": "sin reconocer" if id_[0] == "X" else nombres[x[0]], "cuarto": cuartos[x[2].id] if x[2] else "afuera"} for id_, x in puestos]
    partes = [{"type": "text", "text": "Lo que encontró el programa:\n" + json.dumps({
        "simbolos": datos, "sin_reconocer": [{"id": f"X{k}", "veces": sum(s.forma == i for s in l.simbolos)} for k, i in enumerate(faltan, 1)],
        "tipos_permitidos": nombres}, ensure_ascii=False)}]
    por_planta = Counter(x[1].id for _, x in puestos)
    p = segunda._proyecto(t, e).model_copy(update={"dispositivos": [
        _dispositivo(id_, "salida-equipo" if id_[0] == "X" else x[0], *x[1:5], None).model_copy(update={"tipo": "medidor" if id_[0] == "X" else x[0]}) for id_, x in puestos]})
    for nivel_id, _ in por_planta.most_common(MAX_PLANTAS):
        contrato, salida = carpeta / "ejemplo.json", carpeta / "ejemplo.png"
        contrato.write_text(p.model_dump_json(), encoding="utf-8")
        _aislado(carpeta, "retratar", original, contrato, nivel_id, salida, "--instalacion")
        partes.append(_imagen(salida.read_bytes()))
    if faltan:
        partes.append(_imagen(hoja([l.formas[i] for i in faltan])))
    vistos, costumbres = entender(pedidos.conversar(cfg, [{"role": "system", "content": INSTRUCCIONES}, {"role": "user", "content": partes}], segunda.ESPERA_S))
    formas = list(l.formas)
    for v in vistos:
        k = int(v.id[1:]) if v.id[:1] == "X" and v.id[1:].isdigit() else 0
        if 1 <= k <= len(faltan) and v.seguridad != "baja" and (v.tipo == "ninguno" or v.tipo in nombres):
            formas[faltan[k - 1]] = formas[faltan[k - 1]].model_copy(update={"tipo": v.tipo, "segun": "IA"})
    print(f"ejemplo, trabajo {t['id']}: {sum(f.segun == 'IA' for f in formas)} de {len(faltan)} símbolos, {len(costumbres)} costumbres", file=sys.stderr)
    return l.model_copy(update={"formas": formas, "costumbres": costumbres, "mirada": True})


def _toca(con: psycopg.Connection, archivo_id) -> bool:
    """Solo los planos de los que se aprende: en uno entregado los cuartos y los símbolos son los del programa."""
    return (con.execute("SELECT rol FROM archivos WHERE id = %s", [archivo_id]).fetchone()["rol"] == "electrico_historico"
            and con.execute("SELECT count(*) AS n FROM trabajos WHERE tipo = 'leer' AND tomado > now() - interval '1 day'").fetchone()["n"] <= POR_DIA)


def mirar(cfg: Config, t: dict, lectura: LecturaElectrica, original: Path, carpeta: Path) -> LecturaElectrica:
    if not cfg.hermes_url:
        return lectura
    with conectar(cfg.base_datos) as con:
        if not _toca(con, t["archivo_id"]):
            return lectura
    try:
        lectura = lectura.model_copy(update={"planta": nombrar_cuartos(cfg, t, lectura.planta, original, carpeta)})
        return _mirar(cfg, t, lectura, original, carpeta)
    except Exception as x:  # ni el plano ni la respuesta van al registro
        print(f"ejemplo, trabajo {t['id']}: {type(x).__name__}{f' {x.code}' if isinstance(x, urllib.error.HTTPError) else ''}", file=sys.stderr)
        return lectura
