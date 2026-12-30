"""Diagrama unifilar de telecomunicaciones: de la calle al gabinete y de ahí a cada salida."""
import math

from ezdxf.enums import TextEntityAlignment as TA

from electricos.calc.base import con_supuestos
from electricos.calc.reglas import cargar
from electricos.diseno.asentar import CIELO, PLANTA, altura
from electricos.diseno.cuadros import REVISAR, calibre, numero
from electricos.diseno.edificio import es_edificio
from electricos.diseno.lienzo import Lienzo
from electricos.modelo import Proyecto

CAPA = "detalles"
PASO = 0.5
L = 0.1


def salidas(p: Proyecto) -> list[tuple[str, bool, float | None]]:
    """El cuarto de cada salida, si está junto a un televisor y los metros desde el gabinete, subiendo por el cielo."""
    piso = {n.id: i for i, n in enumerate(p.niveles)}
    cuartos = {r.id: (r.tipo.valor or REVISAR).replace("-", " ").upper() for r in p.recintos}
    caja = next((d for d in p.dispositivos if d.tipo == "caja-telecom"), None)
    suyas, lista = [d for d in p.dispositivos if d.tipo == "telecom"], []
    con_tele = {min(cerca, key=lambda d: math.dist(t.posicion, d.posicion)).id for t in p.dispositivos if t.tipo == "toma-tv"
                if (cerca := [d for d in suyas if d.recinto_id == t.recinto_id])}
    for d in suyas:
        metros = caja and (abs(caja.posicion[0] - d.posicion[0]) + abs(caja.posicion[1] - d.posicion[1])
                           + PLANTA * abs(piso[caja.nivel_id] - piso[d.nivel_id]) + max(CIELO - altura(caja), 0) + max(CIELO - altura(d), 0))
        planta = f", {next(n.nombre for n in p.niveles if n.id == d.nivel_id).upper()}" if len(p.niveles) > 1 else ""
        lista.append((cuartos.get(d.recinto_id, REVISAR) + planta, d.id in con_tele, metros))
    return lista


def alto(p: Proyecto) -> float:
    return 2.4 + PASO * max(len(salidas(p)), 4)


def dibujar(z: Lienzo, p: Proyecto, de: str = "") -> None:
    """Hacia abajo desde (0, 0)."""
    c, lista = cargar().por_id["criterio-telecom"].parametros, salidas(p)
    canal = con_supuestos(p.requisitos.condiciones)[0].canalizacion.valor or REVISAR

    def txt(s: str, q, al: TA = TA.MIDDLE_LEFT, alto: float = L) -> None:
        z.texto(s, q, alto, CAPA, al, color=1 if REVISAR in s else 256)

    def linea(*q, **k) -> None:
        z.linea(*q, capa=CAPA, **k)
    txt(f"DIAGRAMA UNIFILAR DE TELECOMUNICACIONES{de}", (0, -0.12), alto=L * 1.4)
    arriba, abajo = -0.8, -0.8 - PASO * max(len(lista), 4)
    medio = (arriba + abajo) / 2
    linea((0, medio - 0.3), (1.5, medio - 0.3), (1.5, medio + 0.3), (0, medio + 0.3), cerrar=True)
    txt("RED DE LA", (0.75, medio + 0.09), TA.MIDDLE_CENTER)
    txt("COMPAÑÍA", (0.75, medio - 0.09), TA.MIDDLE_CENTER)
    linea((1.5, medio), (4.6, medio), grosor=50)
    txt(c["entrada"], (3.05, medio + 0.14), TA.MIDDLE_CENTER)
    txt(f"TUBO {c['tubo_entrada']} {canal}", (3.05, medio - 0.14), TA.MIDDLE_CENTER)
    linea((4.6, abajo), (6.2, abajo), (6.2, arriba), (4.6, arriba), cerrar=True, grosor=50)
    h = next((d.altura_m.valor for d in p.dispositivos if d.tipo == "caja-telecom"), None)
    for i, s in enumerate(("GABINETE DE", "TELECOM.", f"h = {numero(h, 2)}{' m' if h else ''}")):
        txt(s, (5.4, medio + 0.2 - 0.2 * i), TA.MIDDLE_CENTER)
    # Tierra
    linea((5.4, abajo), (5.4, abajo - 0.6))
    for k, m in enumerate((0.18, 0.12, 0.06)):
        linea((5.4 - m, abajo - 0.6 - k * 0.06), (5.4 + m, abajo - 0.6 - k * 0.06))
    txt(f"TIERRA {calibre(c['tierra'])}, TUBO {c['tubo_tierra']} {canal},", (5.7, abajo - 0.45))
    txt(f"UNIDA AL ELECTRODO {'DEL EDIFICIO' if es_edificio(p) else 'DE LA CASA'}", (5.7, abajo - 0.63))
    for i, (cuarto, tele, metros) in enumerate(lista):
        y = arriba - (i + 0.5) * PASO
        linea((6.2, y), (10.4, y))
        txt(f"{c['red']}{' + ' + c['television'] if tele else ''}", (6.35, y + 0.11))
        txt(f"TUBO {c['tubo_salida']} {canal}, {numero(metros, 1)}{' m' if metros else ''}", (6.35, y - 0.11), alto=0.08)
        linea((10.4, y - 0.09), (10.6, y - 0.09), (10.5, y + 0.09), cerrar=True)
        txt(cuarto, (10.75, y))
    if not lista:
        txt(f"SALIDAS: {REVISAR}", (6.35, medio))
