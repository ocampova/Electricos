"""La ubicación de la casa. Cada cambio es una fila nueva; con la instalación aprobada, el plano se genera otra vez."""
import psycopg
from shapely import Polygon

from electricos.diseno.croquis import escala
from electricos.flujo import revisiones
from electricos.flujo.base import auditar
from electricos.ubicacion import CoordenadaInvalida, Ubicacion


def ultima(con: psycopg.Connection, proyecto_id) -> tuple[int, Ubicacion] | tuple[None, None]:
    f = con.execute("SELECT id, contenido FROM ubicaciones WHERE proyecto_id = %s ORDER BY id DESC LIMIT 1", [proyecto_id]).fetchone()
    return (f["id"], Ubicacion.desde_json(f["contenido"])) if f else (None, None)


def ver(con: psycopg.Connection, proyecto_id) -> dict:
    u = ultima(con, proyecto_id)[1] or Ubicacion()
    return {**u.model_dump(mode="json"), "crtm05": u.crtm05, "escala": escala(u)}


def hay(con: psycopg.Connection, proyecto_id) -> bool:
    u = ultima(con, proyecto_id)[1]
    return u is not None and not u.vacia


def guardar(con: psycopg.Connection, proyecto_id, u: Ubicacion, usuario_id) -> None:
    try:
        u.crtm05
    except CoordenadaInvalida as e:
        raise revisiones.CambioInvalido(str(e)) from None
    if u.lote and (len(u.lote) < 3 or not (g := Polygon(u.lote)).is_valid or g.area < 1):
        raise revisiones.CambioInvalido("El lote tiene lados que se cruzan. Bórrelo y dibújelo otra vez")
    revisiones.bloquear(con, proyecto_id)
    if u == (ultima(con, proyecto_id)[1] or Ubicacion()):
        return
    con.execute("INSERT INTO ubicaciones (proyecto_id, contenido, creada_por) VALUES (%s, %s, %s)", [proyecto_id, u.model_dump_json(), usuario_id])
    auditar(con, usuario_id, "ubicacion_guardada", proyecto_id)
    r = revisiones.ultima(con, proyecto_id)
    if r and revisiones.aprobacion(con, proyecto_id, r["proyecto"], revisiones.DISENO):
        repetir_plano(con, r["proyecto"].niveles[0].archivo_id, r["id"])  # la lámina va con la primera planta


def repetir_plano(con: psycopg.Connection, archivo_id, revision_id) -> None:
    con.execute("INSERT INTO trabajos (tipo, archivo_id, revision_id) VALUES ('electrico', %s, %s) ON CONFLICT DO NOTHING", [archivo_id, revision_id])
