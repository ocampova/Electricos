"""Cambios pedidos con palabras. La web los anota, el worker se los pasa a Hermes y aplica lo que quede propuesto.

Hermes no toca la base ni los archivos: usa las herramientas de `mcp_servidor`. Lo que resulta es una revisión más, sin aprobar.
"""
import json
import sys
import threading
import time
import urllib.error
import urllib.request

import psycopg

from electricos import unidades
from electricos.config import Config
from electricos.diseno.asentar import asentar
from electricos.diseno.cambios import Operacion, aplicar, contar
from electricos.diseno.revisar import revisar
from electricos.flujo import diseno, repaso, revisiones
from electricos.flujo.base import auditar, conectar
from electricos.modelo import Proyecto

LIMITE_S = 240
HUERFANO_S = LIMITE_S * 2
POR_DIA = 50  # por equipo de trabajo: cada pedido le cuesta dinero al dueño
MAX_TEXTO = 1000
MAX_LLAMADAS = 20  # de herramientas por pedido
MAX_OPERACIONES = 80
EN_PANTALLA = 30  # mensajes de la conversación que se muestran
EN_CONTEXTO = 8  # los que recibe el asistente

INSTRUCCIONES = """Usted ayuda a corregir el borrador de una instalación eléctrica de vivienda en Costa Rica. Conteste en español, sin tecnicismos, en tres oraciones o menos.

1. Llame a leer_instalacion con el código del pedido.
2. Decida los cambios mínimos que cumplen lo pedido y llame a proponer_cambios con todos a la vez. Cada llamada reemplaza a la anterior.
3. No conteste con una pregunta si puede hacer algo útil. Si falta un dato, suponga lo más razonable, hágalo y diga qué supuso: la persona puede deshacerlo o corregirlo en el siguiente mensaje. Lo que el plano no dibuja se deduce de los muebles: un televisor va en la pared frente al sofá o a la cama. Pregunte solo si no hay forma de avanzar.
4. Si devuelve errores o avisos nuevos, corríjalos y vuelva a llamar. No insista más de tres veces.
5. Diga qué cambió y qué no pudo hacer.

El mensaje puede traer la conversación anterior; úsela para entender respuestas cortas como «sí» o «en la de enfrente». Lo que devuelve leer_instalacion es el estado actual y manda sobre lo conversado.
Si es un edificio, cada cuarto dice su apartamento (SC es de todos) y los circuitos CA1, CA2… son del apartamento A. Nunca conecte algo de un apartamento al circuito de otro. Si la persona no dice cuál apartamento, haga el cambio en todos los que tengan ese cuarto y dígalo.
Las coordenadas están en metros. No calcule calibres ni protecciones: eso lo hace el programa después. No diga que algo cumple la norma ni que quedó aprobado: lo revisa una persona.
Si lo pedido no trata de ubicar, cambiar o quitar dispositivos eléctricos, o no se entiende, no cambie nada y dígalo."""


class PedidoCerrado(ValueError):
    """El asistente puede leer este motivo; los demás errores no salen del servidor."""


def crear(con: psycopg.Connection, proyecto_id, numero: int, texto: str, usuario_id) -> dict:
    r = diseno.vigente(con, proyecto_id, numero)
    if not diseno.tiene(r["proyecto"]):
        raise revisiones.CambioInvalido("Primero hay que proponer la instalación")
    repaso.soltar(con, proyecto_id)
    hoy = con.execute("SELECT count(*) AS n FROM pedidos k JOIN proyectos p ON p.id = k.proyecto_id WHERE NOT k.interno AND k.creado > now() - interval '1 day' "
                      "AND p.equipo_id = (SELECT equipo_id FROM proyectos WHERE id = %s)", [proyecto_id]).fetchone()["n"]
    if hoy >= POR_DIA:
        raise revisiones.CambioInvalido(f"El equipo ya hizo {POR_DIA} pedidos hoy")
    fila = con.execute("INSERT INTO pedidos (proyecto_id, revision_id, texto, creado_por) VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id",
                       [proyecto_id, r["id"], texto.strip(), usuario_id]).fetchone()
    if fila is None:
        raise revisiones.CambioInvalido("Ya hay un pedido en curso en este proyecto")
    auditar(con, usuario_id, "cambio_pedido", proyecto_id, pedido=str(fila["id"]))
    return fila


def conversacion(con: psycopg.Connection, proyecto_id, cuantos: int = EN_PANTALLA) -> list[dict]:
    """Los últimos pedidos, del más viejo al más nuevo."""
    return con.execute(
        "SELECT k.id, k.texto, k.estado, k.respuesta, k.creado, k.deshecho IS NOT NULL AS deshecho, base.numero AS base, r.numero AS revision FROM pedidos k "
        "JOIN revisiones base ON base.id = k.revision_id LEFT JOIN revisiones r ON r.pedido_id = k.id "
        "WHERE k.proyecto_id = %s AND NOT k.interno AND base.numero > (SELECT desde_revision FROM proyectos WHERE id = k.proyecto_id) ORDER BY k.creado DESC LIMIT %s", [proyecto_id, cuantos]).fetchall()[::-1]


def ultimo(con: psycopg.Connection, proyecto_id) -> dict | None:
    return next(iter(conversacion(con, proyecto_id, 1)), None)


def deshacer(con: psycopg.Connection, proyecto_id, pedido_id, usuario_id) -> dict:
    """Vuelve a la instalación de antes del pedido, si nadie la cambió después."""
    k, r = ultimo(con, proyecto_id), revisiones.ultima(con, proyecto_id)
    if k is None or k["id"] != pedido_id or k["revision"] is None or k["revision"] != r["numero"]:
        raise revisiones.Desactualizada
    antes = Proyecto.desde_json(con.execute("SELECT contenido FROM revisiones WHERE proyecto_id = %s AND numero = %s", [proyecto_id, k["base"]]).fetchone()["contenido"])
    campos = {**revisiones.campos_de(r["proyecto"]), "dispositivos": antes.dispositivos, "tableros": antes.tableros}
    fila = revisiones.guardar(con, proyecto_id, campos, r, r["avisos"], usuario_id=usuario_id)
    con.execute("UPDATE pedidos SET deshecho = now() WHERE id = %s", [pedido_id])
    auditar(con, usuario_id, "pedido_deshecho", proyecto_id, numero=fila["numero"], pedido=str(pedido_id))
    return fila


# --- Lo que ve y puede hacer el asistente ---

def _abierto(con: psycopg.Connection, pedido_id: str) -> tuple[dict, Proyecto]:
    fila = con.execute("UPDATE pedidos SET llamadas = llamadas + 1 WHERE id = %s AND estado = 'en_curso' AND llamadas < %s RETURNING id, revision_id",
                       [pedido_id, MAX_LLAMADAS]).fetchone()
    if fila is None:
        raise PedidoCerrado("Ese pedido no está abierto o ya usó todas sus consultas")
    return fila, Proyecto.desde_json(con.execute("SELECT contenido FROM revisiones WHERE id = %s", [fila["revision_id"]]).fetchone()["contenido"])


def _avisos(p) -> list[dict]:
    return [{"aviso": h["texto"], "objetos": h["objetos"], "impide_aprobar": h["bloquea"]} for h in revisar(p)]


def leer(con: psycopg.Connection, pedido_id: str) -> dict:
    """Geometría y tipos. Sin nombres, textos del plano, archivos ni identificadores del proyecto."""
    from electricos.diseno.catalogo import catalogo
    _, p = _abierto(con, pedido_id)
    corto = lambda q: [round(x, 2) for x in q]  # noqa: E731
    return {
        "plantas": [{"id": n.id, "orden": i} for i, n in enumerate(p.niveles, 1)],
        "cuartos": [{"id": r.id, "planta": r.nivel_id, "tipo": r.tipo.valor, "exterior": bool(r.exterior.valor), **({"apartamento": r.unidad.valor} if r.unidad.valor else {}), "contorno": [corto(q) for q in r.poligono]} for r in p.recintos],
        "aberturas": [{"planta": a.nivel_id, "tipo": a.tipo, "extremos": [corto(q) for q in a.extremos]} for a in p.aberturas],
        "muebles": [{"tipo": m.tipo, "cuarto": m.recinto_id, "posicion": corto(m.posicion)} for m in p.muebles],
        "tableros": [{"id": t.id, "nombre": unidades.rotulo(t.id), "planta": t.nivel_id, "posicion": corto(t.posicion), "viene_de": t.alimentado_por} for t in p.tableros if t.posicion],
        "circuitos": [{"id": c.id, "uso": c.uso, "volts": c.volts, "tablero": c.tablero_id} for c in p.circuitos],
        "dispositivos": [{"id": d.id, "tipo": d.tipo, "planta": d.nivel_id, "cuarto": d.recinto_id, "posicion": corto(d.posicion), "altura_m": d.altura_m.valor,
                          "circuito": d.circuito_id, **({"controla": d.controla} if d.controla else {})} for d in p.dispositivos],
        "tipos": {k: {"nombre": t.nombre, "clase": t.clase, "de_pared": t.muro, "altura_m": t.altura_m, "volts": t.volts} for k, t in catalogo().tipos.items()},
        "avisos": _avisos(p)}


def proponer(con: psycopg.Connection, pedido_id: str, operaciones: list[Operacion]) -> dict:
    """Comprueba los cambios y los deja anotados. No crea ninguna revisión."""
    _, p = _abierto(con, pedido_id)
    if len(operaciones) > MAX_OPERACIONES:
        return {"aceptado": False, "errores": [f"Son más de {MAX_OPERACIONES} operaciones"]}
    estado, errores = aplicar(p, operaciones)
    if not errores:
        try:
            nuevo = Proyecto(**asentar(diseno.editar(p, diseno.Cambios(base=1, **estado), "propuesto")))
        except revisiones.CambioInvalido as e:
            errores = [str(e)]
    if errores:
        return {"aceptado": False, "errores": errores}
    con.execute("UPDATE pedidos SET propuesta = %s::jsonb WHERE id = %s", [json.dumps([o.model_dump() for o in operaciones]), pedido_id])
    antes = {(h["texto"], *h["objetos"]) for h in revisar(p)}
    return {"aceptado": True, "resultado": contar(p.dispositivos, nuevo.dispositivos),
            "avisos_nuevos": [{"aviso": h["texto"], "objetos": h["objetos"]} for h in revisar(nuevo) if (h["texto"], *h["objetos"]) not in antes]}


# --- El worker ---

def tomar(con: psycopg.Connection) -> dict | None:
    con.execute("UPDATE pedidos SET estado = 'fallido', respuesta = 'El asistente no contestó a tiempo. Pruebe de nuevo.', terminado = now() "
                "WHERE estado = 'en_curso' AND tomado < now() - make_interval(secs => %s)", [HUERFANO_S])
    return con.execute("UPDATE pedidos SET estado = 'en_curso', tomado = now() WHERE id = (SELECT id FROM pedidos WHERE estado = 'pendiente' "
                       "ORDER BY creado FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING id, proyecto_id, revision_id, texto, interno").fetchone()


def _antes(con: psycopg.Connection, k: dict) -> str:
    """Lo conversado en el proyecto, con lo que de verdad pasó en el plano."""
    lineas = []
    for x in conversacion(con, k["proyecto_id"], EN_CONTEXTO + 1):
        if x["id"] == k["id"]:
            continue
        fallo = x["estado"] == "fallido"
        paso = "no se pudo atender" if fallo else "la persona lo deshizo" if x["deshecho"] else "el plano cambió" if x["revision"] else "el plano no cambió"
        lineas += [f"Persona: {x['texto']}", f"Usted ({paso}): {'' if fallo else x['respuesta']}".rstrip(": ")]
    return "Conversación anterior:\n" + "\n".join(lineas) + "\n\n" if lineas else ""


def conversar(cfg: Config, mensajes: list[dict], espera_s: int = LIMITE_S) -> str:
    cuerpo = {"model": "hermes-agent", "stream": False, "messages": mensajes}
    peticion = urllib.request.Request(cfg.hermes_url.rstrip("/") + "/v1/chat/completions", json.dumps(cuerpo).encode(),
                                      {"Content-Type": "application/json", "Authorization": f"Bearer {cfg.hermes_clave}"})
    with urllib.request.urlopen(peticion, timeout=espera_s) as r:
        texto = json.load(r)["choices"][0]["message"]["content"]
    return (texto or "").strip()


def _preguntar(cfg: Config, k: dict, antes: str) -> str:
    if k["interno"]:
        with conectar(cfg.base_datos) as con:
            contenido = con.execute("SELECT contenido FROM revisiones WHERE id = %s", [k["revision_id"]]).fetchone()["contenido"]
        return conversar(cfg, repaso.mensajes(cfg, k, contenido))[:2000]
    return conversar(cfg, [
        {"role": "system", "content": INSTRUCCIONES},
        {"role": "user", "content": f"Código del pedido: {k['id']}\n\n{antes}Lo que pide la persona ahora:\n{k['texto']}"}])[:2000]


def _aplicar(con: psycopg.Connection, k: dict, respuesta: str) -> None:
    """La revisión se hace otra vez desde lo anotado: el asistente nunca entrega un proyecto."""
    fila = con.execute("SELECT propuesta, creado > now() - make_interval(secs => %s) AS a_tiempo FROM pedidos WHERE id = %s AND estado = 'en_curso' FOR UPDATE",
                       [repaso.ESPERA_S, k["id"]]).fetchone()
    if fila is None:
        return
    if k["interno"] and not fila["a_tiempo"]:  # la persona ya está trabajando sobre la del programa
        fila["propuesta"] = None
    estado = "listo"
    if fila["propuesta"]:
        revisiones.bloquear(con, k["proyecto_id"])
        r = revisiones.ultima(con, k["proyecto_id"])
        if r is None or r["id"] != k["revision_id"]:
            estado, respuesta = "fallido", "Alguien guardó otros cambios mientras el asistente trabajaba. Pídalo de nuevo."
        else:
            cambios, errores = aplicar(r["proyecto"], [Operacion.model_validate_json(json.dumps(o)) for o in fila["propuesta"]])
            if errores:
                raise ValueError("la propuesta guardada ya no se puede aplicar")
            campos = asentar(diseno.editar(r["proyecto"], diseno.Cambios(base=r["numero"], **cambios), "propuesto"))
            if k["interno"]:
                nuevo = Proyecto(**campos)
                peor, cuenta = repaso.empeora(r["proyecto"], nuevo), contar(r["proyecto"].dispositivos, nuevo.dispositivos)
                print(f"repaso {k['id']}: {'descartado' if peor else 'aplicado'} {cuenta}", file=sys.stderr)
                if peor:
                    campos = revisiones.campos_de(r["proyecto"])
            if campos != revisiones.campos_de(r["proyecto"]):
                # El repaso es parte de la propuesta: lo que una persona corrija después es lo que se aprende.
                revisiones.guardar(con, k["proyecto_id"], campos, r, r["avisos"], pedido_id=k["id"], propuesta=k["interno"])
    con.execute("UPDATE pedidos SET estado = %s, respuesta = %s, terminado = now() WHERE id = %s", [estado, respuesta or "Listo.", k["id"]])


def atender_uno(cfg: Config) -> bool:
    with conectar(cfg.base_datos) as con:
        k = tomar(con)
        antes = _antes(con, k) if k else ""
    if k is None:
        return False
    try:
        respuesta = _preguntar(cfg, k, antes)
        with conectar(cfg.base_datos) as con:
            _aplicar(con, k, respuesta)
    except Exception as e:  # el texto de la persona no va al registro
        print(f"pedido {k['id']}: {type(e).__name__}{f' {e.code}' if isinstance(e, urllib.error.HTTPError) else ''}", file=sys.stderr)
        with conectar(cfg.base_datos) as con:
            con.execute("UPDATE pedidos SET estado = 'fallido', respuesta = 'El asistente no está disponible. Pruebe de nuevo en unos minutos.', "
                        "terminado = now() WHERE id = %s AND estado = 'en_curso'", [k["id"]])
    return True


def atender(cfg: Config, pausa_s: float = 2) -> None:
    """En un hilo aparte: una conversación tarda minutos y no debe frenar los planos."""
    def ciclo() -> None:
        while True:
            try:
                if atender_uno(cfg):
                    continue
            except Exception as e:
                print(f"pedidos: {type(e).__name__}", file=sys.stderr)
            time.sleep(pausa_s)
    if cfg.hermes_url:
        threading.Thread(target=ciclo, daemon=True, name="pedidos").start()
