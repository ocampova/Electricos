"""El plano eléctrico: el DXF original intacto, con la instalación en capas nuevas y los cuadros al lado."""
import math
from pathlib import Path

from ezdxf.document import Drawing
from ezdxf.enums import TextEntityAlignment as TA

from electricos import unidades
from electricos.calc.base import con_supuestos
from electricos.diseno import cuadros
from electricos.diseno.asentar import TABLERO, espacios, rutas
from electricos.diseno.catalogo import catalogo, clase
from electricos.diseno import croquis, detalles, telecom
from electricos.diseno.cajetin import Cajetin
from electricos.diseno.edificio import es_edificio, recortar
from electricos.diseno.laminas import OCULTAS, Zona, agregar_laminas
from electricos.diseno.lienzo import (Lienzo, al_archivo, cajas, crear_bloques, crear_capas, crear_estilo, espacio_libre)
from electricos.diseno.unifilar import ANCHO as ANCHO_UNIFILAR
from electricos.diseno.unifilar import alto_de, alto_general, dibujar_general, dibujar_tablero
from electricos.extract.control import MARCA
from electricos.ingest.lectura import abrir
from electricos.modelo import Dispositivo, Nivel, Proyecto, Punto
from electricos.ubicacion import Ubicacion

LETRA = 0.1  # m: 2 mm en papel a escala 1:50
FILA = 0.24
ROJO = 1


def _hacia(d: Dispositivo, metros: float) -> Punto:
    """Un punto hacia dentro del cuarto desde un dispositivo de pared, o a un lado de uno de cielo."""
    if not catalogo().tipos[d.tipo].muro:
        return d.posicion[0] + metros * 0.75, d.posicion[1] + metros * 0.5
    g = math.radians(d.rotacion_grados)
    return d.posicion[0] - math.sin(g) * metros, d.posicion[1] + math.cos(g) * metros


def _cuerpo(d: Dispositivo) -> Punto:
    """El centro del símbolo, a donde llega el cable."""
    return _hacia(d, 0.11) if catalogo().tipos[d.tipo].muro else d.posicion


def _acortar(a: Punto, b: Punto, m: float) -> tuple[Punto, Punto]:
    """Quita `m` en cada punta para no pisar los símbolos."""
    largo = math.dist(a, b)
    if largo <= 2.2 * m:
        return a, b
    x, y = (b[0] - a[0]) / largo * m, (b[1] - a[1]) / largo * m
    return (a[0] + x, a[1] + y), (b[0] - x, b[1] - y)


def _de_luces(d: Dispositivo) -> bool:
    return clase(d.tipo) in ("luz", "apagador")


def _marcas(z: Lienzo, a: Punto, b: Punto, cuantos: int | None, capa: str, curva: float = 0.1) -> None:
    """Una raya por conductor sobre el tramo de tubería: fases, neutro y, con su símbolo en la punta, la tierra."""
    largo = math.dist(a, b)
    if not cuantos or largo < 0.07 * cuantos + 0.2:
        return
    u = (b[0] - a[0]) / largo, (b[1] - a[1]) / largo
    n = (-u[1], u[0]) if u[0] < 0 or (u[0] == 0 and u[1] > 0) else (u[1], -u[0])  # hacia abajo en el papel
    x, y = (a[0] + b[0]) / 2 + u[1] * largo * curva, (a[1] + b[1]) / 2 - u[0] * largo * curva

    def q(s: float, r: float) -> Punto:
        return x + u[0] * s + n[0] * r, y + u[1] * s + n[1] * r
    for i in range(cuantos):
        s, tierra = (i - (cuantos - 1) / 2) * 0.07, i == cuantos - 1
        z.linea(q(s, -0.09), q(s, 0.13 if tierra else 0.09), capa=capa)
        for k, ancho in enumerate((0.05, 0.033, 0.016) if tierra else ()):
            z.linea(q(s - ancho, 0.13 + 0.018 * k), q(s + ancho, 0.13 + 0.018 * k), capa=capa)


def _control(suyos: dict[str, Dispositivo]) -> list[tuple[Dispositivo, Dispositivo]]:
    """Cada apagador con su luz más cercana, y las luces que encienden juntas, encadenadas."""
    pares, hechas = [], set()
    for d in suyos.values():
        luces = [suyos[i] for i in d.controla if i in suyos]
        if not luces:
            continue
        cerca = min(luces, key=lambda x: math.dist(x.posicion, d.posicion))
        pares.append((d, cerca))
        if (grupo := frozenset(x.id for x in luces)) in hechas:
            continue
        hechas.add(grupo)
        unidas, quedan = [cerca], [x for x in luces if x.id != cerca.id]
        while quedan:
            a, b = min(((a, b) for a in unidas for b in quedan), key=lambda q: math.dist(q[0].posicion, q[1].posicion))
            pares.append((a, b))
            unidas.append(b)
            quedan.remove(b)
    return pares


def _planta(z: Lienzo, p: Proyecto, n: Nivel, bloques: dict[str, str], tramos: dict) -> None:
    tipos, habituales = catalogo().tipos, cuadros.alturas(p)
    suyos = {d.id: d for d in p.dispositivos if d.nivel_id == n.id}
    for d in suyos.values():
        t, r = tipos[d.tipo], p.resultados.dispositivos.get(d.id)
        gfci = bool(r and r.falla_tierra and r.falla_tierra.valor)
        z.simbolo(bloques[d.tipo], d.posicion, d.rotacion_grados, t.capa, {
            "ID": d.id, "CIRCUITO": d.circuito_id or "", "ALTURA": "" if d.altura_m.valor is None else f"{d.altura_m.valor:g}", "PROTECCION": "GFCI" if gfci else ""})
        rotulo = [d.circuito_id] if d.circuito_id and t.clase in ("toma", "equipo", "luz", "detector") else []
        rotulo += ["GFCI"] if gfci else []
        if t.muro and d.altura_m.valor is not None and d.altura_m.valor != habituales[d.tipo]:
            rotulo.append(f"h={cuadros.numero(d.altura_m.valor, 2)}")
        if rotulo:
            z.texto(" ".join(rotulo), _hacia(d, 0.36), 0.09, "textos-luces" if _de_luces(d) else "textos-tomas", TA.MIDDLE_CENTER if t.muro else TA.MIDDLE_LEFT)
    for a, b in _control(suyos):
        z.arco(*_acortar(_hacia(a, 0.14) if clase(a.tipo) == "apagador" else a.posicion, b.posicion, 0.12), "control", tipo="DASHED")
    por_id, edificio = {t.id: t for t in p.tableros}, es_edificio(p)
    for t in (t for t in p.tableros if t.nivel_id == n.id and t.posicion and t.id != unidades.PANEL):
        z.simbolo(bloques["tablero"], t.posicion, t.rotacion_grados, "tablero", {"ID": t.id})
        g = math.radians(t.rotacion_grados)
        z.texto(t.id, (t.posicion[0] - math.sin(g) * 0.24, t.posicion[1] + math.cos(g) * 0.24), LETRA, "tablero", TA.MIDDLE_CENTER)
        # Lo que une dos tableros de distinta planta es una flecha en cada una.
        if t.alimentado_por == unidades.PANEL and (panel := por_id[unidades.PANEL]).posicion:
            _flecha(z, t.posicion, panel.posicion, f"VIENE DE {panel.id}", "tablero")
        for otro in p.tableros:
            if otro.id == unidades.PANEL:
                continue
            if otro.posicion and otro.nivel_id != n.id and (otro.alimentado_por == t.id or t.alimentado_por == otro.id):
                g, q = math.radians(t.rotacion_grados + 45), otro.posicion
                if math.dist(q, t.posicion) < 0.8:  # uno encima del otro: la flecha sale hacia el cuarto
                    q = t.posicion[0] - math.sin(g), t.posicion[1] + math.cos(g)
                _flecha(z, t.posicion, q, f"{'VA A' if otro.alimentado_por == t.id else 'VIENE DE'} {otro.id}", "tablero")
    de = {c.id: por_id[c.tablero_id] for c in p.circuitos}
    for c, lista in tramos.items():
        t = de[c]
        r = p.resultados.circuitos[c].conductores_totales
        for desde, hasta, _ in lista:
            if not (b := suyos.get(hasta)):
                continue
            capa, a = "circuitos-luces" if _de_luces(b) else "circuitos-tomas", suyos.get(desde)
            junto = t.posicion and t.nivel_id == n.id and math.dist(_cuerpo(b), t.posicion) < 1.3
            if desde != TABLERO and a or junto:
                puntas = _acortar(_cuerpo(a), _cuerpo(b), 0.12) if a else _acortar(_cuerpo(b), t.posicion, 0.12)
                z.arco(*puntas, capa)
                _marcas(z, *puntas, r and r.valor, capa)
            elif t.posicion:  # el cable que viene del tablero, o de otra planta, es una flecha
                _marcas(z, *_flecha(z, _cuerpo(b), t.posicion, c if edificio else f"{t.id}-{c}", capa), r and r.valor, capa, 0)
    medidor = next((d for d in suyos.values() if d.tipo == "medidor"), None)
    t = p.tableros[0]
    if medidor and edificio:
        z.texto(f"{unidades.PANEL}, PANEL DE MEDIDORES", _hacia(medidor, 0.75), LETRA, "tablero", TA.MIDDLE_CENTER)
    elif medidor and t.nivel_id == n.id and t.posicion:
        a, b = _cuerpo(medidor), t.posicion
        z.linea(a, (b[0], a[1]), b, capa="tablero", grosor=50, tipo="DASHED")
        z.texto("ACOMETIDA", ((a[0] + b[0]) / 2, a[1] + 0.12), LETRA, "tablero", TA.MIDDLE_CENTER)


def _flecha(z: Lienzo, a: Punto, hacia: Punto, texto: str, capa: str) -> tuple[Punto, Punto]:
    """Dibuja la flecha y devuelve las puntas de su línea."""
    largo = math.dist(a, hacia) or 1
    u = (hacia[0] - a[0]) / largo, (hacia[1] - a[1]) / largo
    r = min(max(largo * 0.6, 0.35), 0.9)
    ini, fin = (a[0] + u[0] * 0.12, a[1] + u[1] * 0.12), (a[0] + u[0] * r, a[1] + u[1] * r)
    z.linea(ini, fin, capa=capa)
    base = (fin[0] - u[0] * 0.12, fin[1] - u[1] * 0.12)
    z.relleno([fin, (base[0] - u[1] * 0.04, base[1] + u[0] * 0.04), (base[0] + u[1] * 0.04, base[1] - u[0] * 0.04)], capa)
    z.texto(texto, (fin[0] + u[0] * 0.08, fin[1] + u[1] * 0.08 + 0.02), 0.09, capa,
            TA.MIDDLE_LEFT if u[0] > 0.3 else TA.MIDDLE_RIGHT if u[0] < -0.3 else TA.MIDDLE_CENTER)
    return ini, base


# --- Cuadros ---


def _tabla(z: Lienzo, x: float, y: float, titulo: str, filas: list[list[str]], anchos: list[float], cabeza: bool = False, bloques: dict | None = None) -> float:
    """Dibuja hacia abajo desde `y` y devuelve dónde termina."""
    z.texto(titulo, (x, y - 0.12), LETRA * 1.4, "cuadros")
    y -= 0.3
    alto, total = FILA * (1.6 if bloques else 1), sum(anchos)
    for i in range(len(filas) + 1):
        z.linea((x, y - i * alto), (x + total, y - i * alto), capa="cuadros")
    cx = x
    for k, ancho in enumerate([0, *anchos]):
        cx += ancho
        z.linea((cx, y), (cx, y - len(filas) * alto), capa="cuadros")
        for i, f in enumerate(filas):
            if k == len(anchos):
                continue
            s, cy = f[k], y - (i + 0.5) * alto
            if bloques and k == 0 and s in bloques:
                z.simbolo(bloques[s], (cx + anchos[0] / 2, cy - (0.12 if catalogo().tipos[s].muro else 0)), 0, catalogo().tipos[s].capa)
                continue
            # Un texto largo se estrecha para no salir de su columna.
            cabe = (anchos[k] - 0.1) / (len(s) * LETRA * 0.95) if s else 1
            z.texto(s, (cx + 0.05, cy), LETRA, "cuadros", color=ROJO if cuadros.REVISAR in s else 256, ancho=round(min(1, cabe), 2))
    return y - len(filas) * alto


ANCHOS = [0.55, 0.55, 3.2, 1.2, 0.45, 0.55, 0.65, 0.95, 1.05, 1.25, 1.05, 1.5, 1.05, 0.65, 0.85, 1.35]
ANCHO = sum(ANCHOS)
ANCHOS_MEDIDORES = [0.9, 2.1, 1.0, 1.4, 1.3, 1.1, 1.2, 1.1, 1.8, 1.2, 0.7, 0.9, 1.6]
ANCHO_TABLEROS = ANCHO + 1.5 + 13.2  # el diagrama de telecomunicaciones es más ancho que el unifilar
ALTO_HOJA = 25.0  # m: lo que cabe en una lámina a escala 1:50
ALTO_MARCA = 0.8
ANCHO_DETALLES = 28.0


def _alto_grupo(p: Proyecto, condiciones, g: list) -> float:
    t = g[0]
    return 1.3 + FILA * (1 + sum(c.tablero_id == t.id for c in p.circuitos) + len(espacios(p, t)) + len(cuadros.sin_circuito(p, condiciones, t)) + len(cuadros.del_tablero(p, condiciones, t)))


def _hojas(p: Proyecto, condiciones) -> list[list[list]]:
    """En un edificio, los tableros que van en cada lámina. Una casa los lleva con el resumen."""
    if not es_edificio(p):
        return []
    hojas, alto = [], 0.0
    for g in cuadros.grupos(p, condiciones):
        a = max(_alto_grupo(p, condiciones, g), _alto_derecho(p, g))
        if hojas and alto + a <= ALTO_HOJA:
            hojas[-1].append(g)
            alto += a
        else:
            hojas.append([g])
            alto = a
    return hojas


def _alto_derecho(p: Proyecto, g: list) -> float:
    """El unifilar y, si es un apartamento, sus telecomunicaciones."""
    u = unidades.de_tablero(g[0].id)
    return alto_de(p, g[0]) + 0.6 + (telecom.alto(recortar(p, u)) + 0.6 if cuadros.corto(g[0].id) == "T1" and u != unidades.COMUN else 0)


def _de_tableros(z: Lienzo, p: Proyecto, hoja: list[list]) -> float:
    """Los cuadros de unos tableros a la izquierda y sus diagramas a la derecha, hacia abajo desde (0, 0). Devuelve cuánto ocupa."""
    condiciones, y = con_supuestos(p.requisitos.condiciones)[0], 0.0
    plantas = {n.id: n.nombre.upper() for n in p.niveles}
    for g in hoja:
        t, u = g[0], unidades.de_tablero(g[0].id)
        titulo = f"TABLERO{'S' if len(g) > 1 else ''} {cuadros.nombres([x.id for x in g])}, 120/240 V, 1 FASE, 3 HILOS" + ("" if len(g) > 1 else f", {plantas[t.nivel_id]}")
        fin = _tabla(z, 0, y, titulo, [cuadros.CIRCUITOS, *cuadros.del_grupo(p, condiciones, g), *cuadros.sin_circuito(p, condiciones, t)], ANCHOS)
        _tabla(z, 0, fin - 0.2, "", [list(f) for f in cuadros.datos_del_grupo(p, condiciones, g)], [4.3, 8.4])
        dibujar_tablero(z.corrido(ANCHO + 1.5, y), p, g)
        if cuadros.corto(t.id) == "T1" and u != unidades.COMUN:
            telecom.dibujar(z.corrido(ANCHO + 1.5, y - alto_de(p, t) - 0.6), recortar(p, u), "" if len(g) == 1 else f" DE {cuadros.nombres([unidades.de_tablero(x.id) for x in g])}")
        y -= max(_alto_grupo(p, condiciones, g), _alto_derecho(p, g))
    return -y


def _alto(p: Proyecto) -> float:
    """Lo mismo que dibuja `_cuadros`: si se pasa, la lámina baja de escala sin necesidad."""
    condiciones, supuestos = con_supuestos(p.requisitos.condiciones)
    primero = max(0.3 + 14 * FILA, _alto_notas(cuadros.notas(p, condiciones, supuestos), ANCHO - 6.6))
    tableros = 0.8 + FILA * len(p.tableros) if es_edificio(p) else sum(_alto_grupo(p, condiciones, [t]) for t in p.tableros)
    return ALTO_MARCA + primero + tableros + 0.8 + (1 + len(cuadros.simbologia(p))) * FILA * 1.6 + 0.2


def _cuadros(z: Lienzo, p: Proyecto, bloques: dict[str, str]) -> None:
    """Hacia abajo desde (0, 0). El resumen va primero, como pide el reglamento."""
    condiciones, supuestos = con_supuestos(p.requisitos.condiciones)
    z.texto(MARCA, (0, -0.25), 0.25, "borrador")
    y = -ALTO_MARCA
    y = min(_tabla(z, ANCHO - 6, y, "TABLA B: RESUMEN DE LA ACOMETIDA", [list(f) for f in cuadros.resumen(p, condiciones)], [3, 3]),
            _notas(z, 0, y, cuadros.notas(p, condiciones, supuestos), ANCHO - 6.6))
    plantas = {n.id: n.nombre.upper() for n in p.niveles}
    if es_edificio(p):
        y = _tabla(z, 0, y - 0.5, f"{unidades.PANEL}, PANEL DE MEDIDORES, 120/240 V, 1 FASE, 3 HILOS", [cuadros.MEDIDORES, *cuadros.medidores(p, condiciones)], ANCHOS_MEDIDORES)
    for t in () if es_edificio(p) else p.tableros:
        titulo = f"TABLERO {t.id}, 120/240 V, 1 FASE, 3 HILOS"
        titulo += f", {plantas[t.nivel_id]}{f', VIENE DE {t.alimentado_por}' if t.alimentado_por else ''}" if len(p.tableros) > 1 else ""
        y = _tabla(z, 0, y - 0.5, titulo, [cuadros.CIRCUITOS, *cuadros.de_circuitos(p, condiciones, t), *cuadros.sin_circuito(p, condiciones, t)], ANCHOS)
        y = _tabla(z, 0, y - 0.2, "", [list(f) for f in cuadros.del_tablero(p, condiciones, t)], [4.3, 8.4])
    _tabla(z, 0, y - 0.5, "SIMBOLOGÍA", [cuadros.SIMBOLOGIA, *cuadros.simbologia(p)], [0.8, 6.4, 1.2, 1.7, 1.7, 1.7], bloques=bloques)


def _renglones(notas: list[str], ancho: float) -> list[list[str]]:
    """Cada nota partida en los renglones que caben."""
    salida = []
    for i, nota in enumerate(notas):
        lineas = [f"{i + 1}."]
        for palabra in nota.split():
            if len(lineas[-1]) + len(palabra) > ancho / (LETRA * 0.95):
                lineas.append("   ")
            lineas[-1] += f" {palabra}"
        salida.append(lineas)
    return salida


def _alto_notas(notas: list[str], ancho: float) -> float:
    return 0.42 + sum(FILA + FILA * 0.8 * (len(x) - 1) for x in _renglones(notas, ancho))


def _notas(z: Lienzo, x: float, y: float, notas: list[str], ancho: float) -> float:
    z.texto("NOTAS", (x, y - 0.12), LETRA * 1.4, "cuadros")
    y -= 0.42
    for lineas in _renglones(notas, ancho):
        for k, linea in enumerate(lineas):
            y -= FILA * 0.8 if k else 0
            z.texto(linea, (x, y), LETRA, "cuadros")
        y -= FILA
    return y


def _cajetin(p: Proyecto, archivo_id: str, u: Ubicacion) -> Cajetin:
    """Las láminas se numeran seguidas aunque cada planta venga en su archivo. La primera planta lleva además las que no son de una planta."""
    propias = {a: len(OCULTAS) * sum(n.archivo_id == a and bool(n.metros_por_unidad.valor) for n in p.niveles) for a in dict.fromkeys(n.archivo_id for n in p.niveles)}
    propias[p.niveles[0].archivo_id] += 2 + len(_hojas(p, con_supuestos(p.requisitos.condiciones)[0])) + (not u.vacia)
    lista = list(propias)
    return Cajetin(u, sum(propias[a] for a in lista[:lista.index(archivo_id)]), sum(propias.values()))


def agregar_electrico(doc: Drawing, p: Proyecto, archivo_id: str, u: Ubicacion | None = None) -> None:
    """Solo agrega: capas, bloques y entidades nuevas. Lo que ya estaba no se toca."""
    niveles = [n for n in p.niveles if n.archivo_id == archivo_id and n.metros_por_unidad.valor]
    if not niveles or not p.tableros:
        raise ValueError("La revisión no tiene un diseño para este archivo")
    u = u or Ubicacion()
    datos, ocupado = _cajetin(p, archivo_id, u), cajas(doc)
    if not doc.linetypes.has_entry("DASHED"):
        doc.linetypes.add("DASHED", [0.75, 0.5, -0.25])
    estilo, capas = crear_estilo(doc), crear_capas(doc)
    bloques, tramos = crear_bloques(doc, estilo), rutas(p)
    for n in niveles:
        f = n.metros_por_unidad.valor
        _planta(Lienzo(doc, capas, estilo, al_archivo(n), f, math.radians(n.rotacion_grados)), p, n, bloques, tramos)
        if n.region:
            (x0, _), (_, y1) = n.region
            doc.modelspace().add_text(MARCA, height=0.25 / f, dxfattribs={"layer": capas["borrador"], "style": estilo}).set_placement((x0, y1 + 0.4 / f))
    if p.niveles[0].archivo_id != archivo_id:
        agregar_laminas(doc, p, niveles, capas, estilo, datos)
        return  # los cuadros van una sola vez, con la primera planta
    n, f = niveles[0], niveles[0].metros_por_unidad.valor
    (_, _), (x1, y1) = n.region or ((0, 0), (max(c[2] for c in ocupado), max(c[3] for c in ocupado)))
    edificio, hojas = es_edificio(p), _hojas(p, con_supuestos(p.requisitos.condiciones)[0])
    alto, ancho = max(_alto(p), alto_general(p)), ANCHO + 1.5 + ANCHO_UNIFILAR
    x = espacio_libre(ocupado, x1 + 1.5 / f, y1 - alto / f, y1, ancho / f, 1 / f)
    _cuadros(Lienzo(doc, capas, estilo, lambda q: (x + q[0] / f, y1 + q[1] / f), f), p, bloques)
    dx = x + (ANCHO + 1.5) / f
    dibujar_general(Lienzo(doc, capas, estilo, lambda q: (dx + q[0] / f, y1 + q[1] / f), f), p)
    arriba, propias = y1 - (ALTO_MARCA - 0.1) / f, [("ACOMETIDA Y MEDIDORES" if edificio else "CUADROS Y UNIFILAR", Zona(x, y1 - alto / f, x + ancho / f, y1 + 0.2 / f, f), False)]
    libre = x + (ancho + 2) / f
    for hoja in hojas:
        h = sum(max(_alto_grupo(p, con_supuestos(p.requisitos.condiciones)[0], g), _alto_derecho(p, g)) for g in hoja)
        hx = espacio_libre(ocupado, libre, y1 - h / f, y1, ANCHO_TABLEROS / f, 1 / f)
        _de_tableros(Lienzo(doc, capas, estilo, lambda q, hx=hx: (hx + q[0] / f, y1 + q[1] / f), f), p, hoja)
        ids = [t.id for g in hoja for t in g]
        propias.append((f"TABLERO{'S' if len(ids) > 1 else ''} {cuadros.nombres(ids)}", Zona(hx - 0.1 / f, y1 - h / f, hx + ANCHO_TABLEROS / f, y1 + 0.2 / f, f), False))
        libre = hx + (ANCHO_TABLEROS + 2) / f
    # Los detalles van en dos columnas: la acometida y la tierra a la izquierda, telecomunicaciones y la zanja a la derecha.
    a_un_lado = 0.0 if edificio else telecom.alto(p) + 0.4  # las telecomunicaciones de un edificio van con cada tablero
    fondo = max(2 * detalles.ALTO, a_un_lado + detalles.ALTO - 0.4)
    ex = espacio_libre(ocupado, libre, y1 - fondo / f, y1, ANCHO_DETALLES / f, 1 / f)
    for dibujo, qx, qy in ((detalles.acometida, 0, 0), (detalles.puesta_a_tierra, 0, detalles.ALTO + 0.4), *([] if edificio else [(telecom.dibujar, 14.2, 0)]),
                            (detalles.zanja, 14.2, a_un_lado)):
        dibujo(Lienzo(doc, capas, estilo, lambda q, qx=qx, qy=qy: (ex + (q[0] + qx) / f, y1 + (q[1] - qy) / f), f), p)
    propias.append(("DETALLES" if edificio else "DETALLES Y TELECOMUNICACIONES", Zona(ex - 0.2 / f, y1 - (fondo + 0.4) / f, ex + ANCHO_DETALLES / f, y1 + 0.2 / f, f), True))
    if not u.vacia:
        ux = espacio_libre(ocupado, ex + (ANCHO_DETALLES + 2) / f, y1 - croquis.ALTO / f, y1, croquis.ANCHO / f, 1 / f)
        z = Lienzo(doc, capas, estilo, lambda q: (ux + q[0] / f, y1 + q[1] / f), f)
        croquis.dibujar(z, u)
        abajo = _tabla(z, croquis.LADO + 1.6, -0.5, "LOCALIZACIÓN", croquis.cuadro(u), [2.2, 5.2])
        _notas(z, croquis.LADO + 1.6, abajo - 0.4, croquis.notas(u), 7.4)
        propias.append(("UBICACIÓN", Zona(ux - 0.2 / f, y1 - croquis.ALTO / f, ux + croquis.ANCHO / f, y1, f), True))
    agregar_laminas(doc, p, niveles, capas, estilo, datos,
                    Zona(x + (ANCHO - 6.1) / f, arriba - (0.5 + 14 * FILA) / f, x + (ANCHO + 0.1) / f, arriba, f), propias)


def escribir_electrico(original: Path, p: Proyecto, archivo_id: str, salida: Path, u: Ubicacion | None = None) -> None:
    with abrir(original) as lectura:
        agregar_electrico(lectura.doc, p, archivo_id, u)
        lectura.doc.saveas(salida)
