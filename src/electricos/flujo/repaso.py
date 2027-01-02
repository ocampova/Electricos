"""El repaso de la instalación recién propuesta, antes de que alguien la vea. El programa la ubica y el asistente corrige lo que un electricista vería mal.

Usa las mismas herramientas y comprobaciones que un pedido. Si falla, tarda o deja algo peor, queda la propuesta del programa.
"""
import base64
import json
import tempfile
from collections import Counter
from pathlib import Path

import psycopg

from electricos.config import Config
from electricos.diseno.revisar import revisar
from electricos.flujo import conocimiento, diseno, revisiones
from electricos.ingest.lectura import sha256
from electricos.modelo import Proyecto

ESPERA_S = 330  # la persona no espera más que esto, y lo que llegue después no se aplica
POR_DIA = 40  # por equipo de trabajo: cada uno le cuesta dinero al dueño
MAX_PLANTAS = 3  # de las que se manda imagen

INSTRUCCIONES = """Usted es un electricista con mucha experiencia en viviendas de Costa Rica. Un programa acaba de ubicar la instalación de una casa con reglas fijas. Usted la revisa y la corrige antes de que la vea la persona que la va a aprobar. Nadie le va a contestar: no haga preguntas.

1. Llame a leer_instalacion con el código del pedido. Mire también las imágenes: el plano en gris, tomacorrientes en rojo, luces en ocre, apagadores en azul, equipos en morado, tableros en negro y lo demás en verde, cada uno con su id. La cuadrícula es de un metro y los números del borde son las coordenadas x, y.
2. Recorra los cuartos uno por uno y busque lo que no serviría en la casa construida:
- Un tomacorriente dentro de la ducha, detrás de una puerta abierta, dentro de un clóset o tapado por un mueble fijo. En el baño va junto al lavamanos. La salida para la ducha eléctrica sí va en la ducha.
- Un equipo dibujado que quedó sin su salida detrás o al lado: cocina, refrigeradora, lavadora, fregadero, televisor. La cocina eléctrica lleva su salida de 240 V.
- Un baño sin luz sobre el lavamanos.
- Un apagador del lado de las bisagras de la puerta, detrás de ella o lejos de la entrada, o que no enciende la luz de su cuarto.
- Luces corridas a un lado del cuarto, o una parte del cuarto a oscuras.
- Un dormitorio sin tomacorrientes a los lados de la cama.
3. Si encuentra algo, llame a proponer_cambios con todos los cambios a la vez. Cada llamada reemplaza a la anterior. Si devuelve errores o avisos nuevos, corríjalos y vuelva a llamar, tres veces como máximo.
4. Corrija solo errores claros, con los cambios mínimos. No cambie algo que sirve por gusto ni para acercarse a un promedio. Si todo está bien, no llame a proponer_cambios: es una buena respuesta.

Los promedios de los planos de ejemplo dicen cuántos tomacorrientes y luces acostumbra poner la oficina por tipo de cuarto. Úselos para decidir en caso de duda.
Las costumbres son lo que se vio en cada plano de ejemplo. Siga la que se repite en dos planos o más, si cabe en este cuarto y no contradice lo anterior. Lo que salió en un solo plano sirve para desempatar.
Si es un edificio, nunca conecte algo de un apartamento al circuito de otro, y haga lo mismo en los apartamentos iguales.
No calcule calibres ni protecciones y no cree circuitos: eso lo hace el programa. Termine con una oración que diga qué cambió."""


def soltar(con: psycopg.Connection, proyecto_id) -> None:
    """Lo que hace una persona manda sobre un repaso que no ha terminado."""
    con.execute("UPDATE pedidos SET estado = 'fallido', respuesta = 'Ya no hacía falta', terminado = now() "
                "WHERE proyecto_id = %s AND interno AND estado IN ('pendiente', 'en_curso')", [proyecto_id])


def encolar(con: psycopg.Connection, proyecto_id, usuario_id) -> bool:
    """Si la última revisión es una propuesta del programa que nadie ha repasado."""
    r = revisiones.ultima(con, proyecto_id)
    if r is None or not con.execute("SELECT propuesta AND pedido_id IS NULL AND NOT EXISTS (SELECT FROM pedidos WHERE revision_id = revisiones.id AND interno) AS falta "
                                    "FROM revisiones WHERE id = %s", [r["id"]]).fetchone()["falta"]:
        return False
    soltar(con, proyecto_id)
    equipo = con.execute("SELECT equipo_id FROM proyectos WHERE id = %s", [proyecto_id]).fetchone()["equipo_id"]
    hoy = con.execute("SELECT count(*) AS n FROM pedidos k JOIN proyectos p ON p.id = k.proyecto_id WHERE k.interno AND k.creado > now() - interval '1 day' "
                      "AND p.equipo_id = %s", [equipo]).fetchone()["n"]
    if hoy >= POR_DIA or not diseno.tiene(r["proyecto"]):
        return False
    # Los promedios van sin decir de qué casas salen.
    promedios = [{"cuarto": f["cuarto"], "cuartos_vistos": f["cuartos"], **{nombre: f[k][1] for k, nombre in (("toma", "tomacorrientes"), ("luz", "luces")) if f[k]}}
                  for f in conocimiento.promedios(con, equipo)]
    return con.execute("INSERT INTO pedidos (proyecto_id, revision_id, texto, creado_por, interno) VALUES (%s, %s, %s, %s, true) ON CONFLICT DO NOTHING",
                       [proyecto_id, r["id"], json.dumps({"promedios": promedios, "costumbres_por_plano": conocimiento.costumbres(con, equipo)}, ensure_ascii=False), usuario_id]).rowcount == 1


def en_curso(con: psycopg.Connection, proyecto_id) -> bool:
    return con.execute("SELECT EXISTS (SELECT FROM pedidos WHERE proyecto_id = %s AND interno AND estado IN ('pendiente', 'en_curso') "
                       "AND creado > now() - make_interval(secs => %s)) AS si", [proyecto_id, ESPERA_S]).fetchone()["si"]


def _imagenes(cfg: Config, p: Proyecto, contenido: str) -> list[dict]:
    from electricos.flujo.trabajos import ErrorDeTrabajo, _aislado
    partes = []
    for i, n in enumerate(p.niveles[:MAX_PLANTAS], 1):
        if not any(r.nivel_id == n.id for r in p.recintos):
            continue
        a = next(x for x in p.archivos if x.id == n.archivo_id)
        with tempfile.TemporaryDirectory(prefix="electricos_") as carpeta:
            original, contrato, salida = Path(carpeta) / f"original.{a.formato}", Path(carpeta) / "proyecto.json", Path(carpeta) / "planta.png"
            cfg.almacen.descargar(a.sha256, original)
            if sha256(original) != a.sha256:
                raise ErrorDeTrabajo("El archivo guardado no coincide con el original")
            contrato.write_text(contenido, encoding="utf-8")
            _aislado(Path(carpeta), "retratar", original, contrato, n.id, salida, "--instalacion")
            imagen = base64.b64encode(salida.read_bytes()).decode()
        partes += [{"type": "text", "text": f"Imagen {i}, de la planta {n.id}:"}, {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{imagen}"}}]
    return partes


def mensajes(cfg: Config, k: dict, contenido: str) -> list[dict]:
    texto = f"Código del pedido: {k['id']}\n\nLos planos de ejemplo de la oficina: {k['texto']}"
    return [{"role": "system", "content": INSTRUCCIONES},
            {"role": "user", "content": [{"type": "text", "text": texto}, *_imagenes(cfg, Proyecto.desde_json(contenido), contenido)]}]


def empeora(antes: Proyecto, despues: Proyecto) -> bool:
    """Algún aviso o incumplimiento que la propuesta del programa no tenía."""
    def males(p: Proyecto) -> Counter:
        c = Counter()
        for h in revisar(p):
            c[h["codigo"]] += max(1, len(h["objetos"]))
        c.update(("norma", v.regla_id) for v in p.validaciones if v.resultado == "no_cumple")
        return c
    return bool(males(despues) - males(antes))
