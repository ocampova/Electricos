"""Los datos del cajetín y la ubicación de la casa. Cada cambio es una fila nueva; con la instalación aprobada, el plano se genera otra vez."""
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
    u = ultima(con, proyecto_id)[1] or _inicial(con, proyecto_id)
    return {**u.model_dump(mode="json"), "crtm05": u.crtm05, "escala": escala(u)}


def _inicial(con: psycopg.Connection, proyecto_id) -> Ubicacion:
    """Un proyecto nuevo empieza con su nombre y con el profesional que el equipo puso de último."""
    nombre = con.execute("SELECT nombre FROM proyectos WHERE id = %s", [proyecto_id]).fetchone()["nombre"]
    f = con.execute("SELECT u.contenido FROM ubicaciones u JOIN proyectos p ON p.id = u.proyecto_id "
                    "WHERE p.equipo_id = (SELECT equipo_id FROM proyectos WHERE id = %s) AND p.eliminado IS NULL ORDER BY u.id DESC LIMIT 1", [proyecto_id]).fetchone()
    antes = Ubicacion.desde_json(f["contenido"]) if f else Ubicacion()
    return Ubicacion(obra=nombre[:200], profesional=antes.profesional, carne=antes.carne)


def hay(con: psycopg.Connection, proyecto_id) -> dict[str, bool]:
    u = ultima(con, proyecto_id)[1] or Ubicacion()
    return {"cajetin": u.propietario is not None, "lamina": not u.vacia}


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
        for archivo_id in dict.fromkeys(n.archivo_id for n in r["proyecto"].niveles):  # el cajetín va en todas las láminas
            repetir_plano(con, archivo_id, r["id"])


def repetir_plano(con: psycopg.Connection, archivo_id, revision_id) -> None:
    con.execute("INSERT INTO trabajos (tipo, archivo_id, revision_id) VALUES ('electrico', %s, %s) ON CONFLICT DO NOTHING", [archivo_id, revision_id])
