"""Convierte un plano eléctrico ya hecho en una casa de la que se puede aprender.

El programa propone sobre los mismos cuartos, y cada símbolo del plano se empareja con lo propuesto. Desde ahí es igual
que una casa corregida aquí: lo que difiere es lo que la oficina hace de otra manera.
"""
import math
from collections import Counter, defaultdict
from statistics import median

from shapely import Point, Polygon
from shapely.affinity import translate

from electricos import unidades
from electricos.diseno.asentar import otro_tablero
from electricos.diseno.catalogo import catalogo, clase
from electricos.diseno.criterios import CERCA, Casa
from electricos.diseno.paredes import Pared, fachada
from electricos.diseno.propuesta import proponer
from electricos.extract.electrico import LecturaElectrica
from electricos.modelo import Dato, Dispositivo, Nivel, NoNegativo, Procedencia, Proyecto, Punto, Recinto, Tablero

MIN_CUARTOS = 3  # aunque no se sepa cuál es cada uno
MIN_DISPOSITIVOS = 5
MIN_REPETIDO = 2  # un símbolo desconocido que sale una sola vez no vale una pregunta
POR_CIRCUITO = (3, 40)  # luces: fuera de esto, lo más probable es que el plano se leyó mal
JUNTO = 0.5  # m: un símbolo dibujado sobre el muro, o por fuera de él, es de ese cuarto
# El plano no siempre distingue estos tomacorrientes: si no dice la altura, se supone el que tocaba ahí.
PARECIDOS = {"toma": ("toma-alta", "toma-tv", "toma-exterior", "toma-240", "toma-extractor"), "luz": ("spot", "spot-pequeno", "colgante")}


def tipos_de(lectura: LecturaElectrica, dichos: dict[str, str]) -> list[str | None]:
    """El tipo de cada forma. Lo que dijo una persona manda."""
    return [dichos.get(f.clave) or f.tipo for f in lectura.formas]


def por_reconocer(lectura: LecturaElectrica, tipos: list[str | None]) -> list[int]:
    """Las formas que vale la pena averiguar: las que se repiten y parecen de la instalación."""
    veces = Counter(s.forma for s in lectura.simbolos)
    pocos = sum(n for i, n in veces.items() if tipos[i] in catalogo().tipos) < 10
    # Fuera de las capas eléctricas casi todo es arquitectura: solo se pregunta si no se reconoció casi nada.
    return [i for i, f in enumerate(lectura.formas) if tipos[i] is None and veces[i] >= MIN_REPETIDO and (f.electrica or pocos) and (f.trazo or f.letras)]


def _copias(niveles: list[Nivel], recintos: list[Recinto]) -> dict[str, tuple[str, Punto]]:
    """Una planta dibujada varias veces, una por lámina: {copia: (original, cuánto moverla)}."""
    de = {n.id: [(r.tipo.valor, Polygon(r.poligono)) for r in recintos if r.nivel_id == n.id] for n in niveles}
    copias = {}
    for i, n in enumerate(niveles):
        for o in niveles[:i]:
            a, b = de[o.id], de[n.id]
            if o.id in copias or len(a) < 2 or not min(len(a), len(b)) * 2 >= max(len(a), len(b)):
                continue
            # El desplazamiento que más cuartos hace coincidir.
            movidas = Counter((round(p.centroid.x - q.centroid.x, 1), round(p.centroid.y - q.centroid.y, 1)) for t, p in a for u, q in b
                              if (t is None or u is None or t == u) and abs(p.area - q.area) < 0.1 * p.area)
            if not movidas:
                continue
            (dx, dy), _ = movidas.most_common(1)[0]
            iguales = sum(any(p.intersection(m := translate(q, dx, dy)).area > 0.8 * max(p.area, m.area) for _, p in a) for _, q in b)
            if iguales >= max(2, 0.7 * min(len(a), len(b))):
                copias[n.id] = o.id, (dx, dy)
                break
    return copias


def _ubicar(lectura: LecturaElectrica, tipos: list[str | None], niveles: list[Nivel], recintos: list[Recinto], paredes: dict[str, Pared],
            copias: dict[str, tuple[str, Punto]]) -> list[tuple[str, Nivel, Recinto | None, Punto, float, float | None, str | None]]:
    """Cada símbolo conocido en su cuarto y pegado a su pared: (tipo, nivel, recinto, punto, giro, altura, id)."""
    formas = {r.id: Polygon(r.poligono) for r in recintos}
    fachadas = {n.id: fachada([r for r in recintos if r.nivel_id == n.id and not r.exterior.valor], []) for n in niveles}
    casas = {k: Polygon(w.anillo) for k, w in fachadas.items() if w}
    salida, por_id = [], {n.id: n for n in niveles}
    cajas = {n.id: Polygon.from_bounds(*_union([formas[r.id].bounds for r in recintos if r.nivel_id == n.id])) for n in niveles if any(r.nivel_id == n.id for r in recintos)}
    for s in lectura.simbolos:
        tipo, forma = tipos[s.forma], lectura.formas[s.forma]
        if tipo not in catalogo().tipos:
            continue
        mejor = None
        for n in niveles:
            if n.id not in cajas:
                continue
            f, (x0, y0) = n.metros_por_unidad.valor, n.origen_archivo
            q = (s.x - x0) * f, (s.y - y0) * f
            d = cajas[n.id].distance(Point(q))
            if d <= 6 and (mejor is None or d < mejor[0]):
                mejor = d, n, q
        if mejor is None:
            continue
        _, n, q = mejor
        if n.id in copias:
            otro, (dx, dy) = copias[n.id]
            n, q = por_id[otro], (q[0] + dx, q[1] + dy)
        cerca = min(((formas[r.id].distance(Point(q)), bool(r.exterior.valor), r) for r in recintos if r.nivel_id == n.id), key=lambda x: x[:2], default=None)
        r = cerca[2] if cerca and cerca[0] <= JUNTO else None
        adentro = r and formas[r.id].distance(Point(q)) < 0.02
        if not adentro and n.id in casas and casas[n.id].distance(Point(q)) > 0.02:
            r = None  # del lado de afuera de la fachada
            if casas[n.id].distance(Point(q)) > (6 if tipo == "medidor" else JUNTO):
                continue
        elif r is None:
            continue
        giro, t = 0.0, catalogo().tipos[tipo]
        w = paredes[r.id] if r else fachadas[n.id]
        if t.muro and w:
            p, g = w.punto(w.lugar(q))
            if math.dist(p, q) <= 0.7:
                q, giro = p, g
        q = round(q[0], 3), round(q[1], 3)
        if any(x[0] == tipo and x[1].id == n.id and math.dist(x[3], q) < 0.12 for x in salida):
            continue  # el mismo, dibujado en otra lámina
        salida.append((tipo, n, r, q, giro, s.altura_m or forma.altura_m, s.id))
    return salida


def _union(cajas: list) -> tuple[float, float, float, float]:
    a, b, c, d = zip(*cajas)
    return min(a), min(b), max(c), max(d)


def _dispositivo(id_: str, tipo: str, n: Nivel, r: Recinto | None, q: Punto, giro: float, altura: float | None) -> Dispositivo:
    return Dispositivo(id=id_, nivel_id=n.id, recinto_id=r and r.id, tipo=tipo, existente=False, posicion=q, rotacion_grados=giro,
                       altura_m=Dato[NoNegativo](valor=altura, estado="revisar" if altura is None else "detectado", origen="plano histórico"),
                       circuito_id=None, controla=[], procedencia=Procedencia(origen="detectado", confianza=None, metodo="plano histórico"))


def _emparejar(propuesto: Proyecto, puestos: list) -> list[Dispositivo]:
    """Los símbolos del plano con el id de lo propuesto al que corresponden: el más cercano del mismo tipo y cuarto."""
    libres = defaultdict(list)
    for d in propuesto.dispositivos:
        libres[d.nivel_id, d.recinto_id].append(d)
    salida, quedan = [], list(range(len(puestos)))
    for igual in (True, False):
        pares = []
        for i in quedan:
            tipo, n, r, q, _, altura, _ = puestos[i]
            for d in libres[n.id, r and r.id]:
                if d.tipo == tipo if igual else altura is None and d.tipo in PARECIDOS.get(tipo, ()):
                    pares.append((math.dist(q, d.posicion), i, d))
        usados = set()
        for _, i, d in sorted(pares, key=lambda x: (x[0], x[1], x[2].id)):
            if i in usados or d not in (lista := libres[d.nivel_id, d.recinto_id]):
                continue
            usados.add(i)
            lista.remove(d)
            _, n, r, q, giro, altura, _ = puestos[i]
            salida.append(_dispositivo(d.id, d.tipo, n, r, q, giro, altura))
        quedan = [i for i in quedan if i not in usados]
    return salida + [_dispositivo(f"h{i}", *puestos[i][:6]) for i in quedan]


def _campos(id_: str, lectura: LecturaElectrica, copias: dict) -> dict:
    from electricos.flujo.revisiones import campos_nuevos
    from electricos.modelo import Archivo
    p = lectura.planta
    archivos = [Archivo(id=a, rol="electrico_historico", formato="dxf", sha256="0" * 64) for a in {n.archivo_id for n in p.niveles}]
    return campos_nuevos(id_) | {"archivos": archivos, **{k: [x for x in getattr(p, k) if (x.id if k == "niveles" else x.nivel_id) not in copias]
                                                          for k in ("niveles", "recintos", "aberturas", "muebles")}}


def _paredes(recintos: list[Recinto], aberturas: list) -> dict[str, Pared]:
    return {r.id: Pared(Polygon(r.poligono), [a for a in aberturas if a.nivel_id == r.nivel_id]) for r in recintos}


def _alturas(lectura: LecturaElectrica, tipos: list[str | None]) -> dict[str, float]:
    """A qué altura va cada cosa, según la simbología. Si un tipo sale con dos alturas, no se sabe."""
    vistas = defaultdict(set)
    for f, t in zip(lectura.formas, tipos):
        if f.altura_m and t in catalogo().tipos and catalogo().tipos[t].muro:
            vistas[t].add(f.altura_m)
    return {t: next(iter(v)) for t, v in vistas.items() if len(v) == 1}


def de_plano(id_: str, lectura: LecturaElectrica, dichos: dict[str, str]) -> tuple[Casa | None, dict]:
    """La casa de un plano subido y un resumen de lo que se leyó. Sin casa, `motivo` dice qué faltó.

    Si la casa no se pudo leer pero sí la simbología, se aprende de eso: `parcial` dice qué faltó."""
    planta, tipos = lectura.planta, tipos_de(lectura, dichos)
    resumen = {"cuartos": sum(r.tipo.valor is not None for r in planta.recintos), "dispositivos": 0, "motivo": None}

    def sin(motivo: str) -> tuple[Casa | None, dict]:
        if not planta.niveles or not (alturas := _alturas(lectura, tipos)):
            return None, {**resumen, "motivo": motivo}
        vacia = Proyecto(**_campos(id_, lectura, {}) | {"recintos": [], "aberturas": [], "muebles": []})
        return Casa(id_, vacia, vacia, frozenset(alturas), alturas=alturas), {**resumen, "parcial": motivo}
    if not planta.niveles or planta.niveles[0].metros_por_unidad.valor is None:
        return sin("sin-escala")
    niveles = [n for n in planta.niveles if any(r.nivel_id == n.id for r in planta.recintos)]
    copias = _copias(niveles, planta.recintos)
    suyos = [r for r in planta.recintos if r.nivel_id not in copias]
    resumen["cuartos"] = sum(r.tipo.valor is not None for r in suyos)
    paredes = _paredes(planta.recintos, planta.aberturas)
    puestos = _ubicar(lectura, tipos, niveles, planta.recintos, paredes, copias)
    resumen["dispositivos"] = len(puestos)
    if len(suyos) < MIN_CUARTOS:
        return sin("sin-cuartos")
    if len(puestos) < MIN_DISPOSITIVOS:
        return sin("sin-simbolos")
    propuesto = Proyecto(**proponer(_campos(id_, lectura, copias)))
    if not propuesto.tableros:
        return sin("sin-cuartos")
    finales = _emparejar(propuesto, [x for x in puestos if x[0] != "tablero"])
    final = propuesto.model_copy(update={"dispositivos": finales, "tableros": _tableros(propuesto, puestos)})
    resumen["circuitos_luz"] = circuitos_de_luz(lectura, tipos, sum(clase(d.tipo) == "luz" for d in finales))
    return Casa(id_, propuesto, final, frozenset(x[0] for x in puestos) | {d.tipo for d in finales}, resumen["circuitos_luz"]), resumen


def circuitos_de_luz(lectura: LecturaElectrica, tipos: list[str | None], luces: int) -> int | None:
    """Cuántos circuitos de luces tiene el plano. None si no lo dice, o si los rótulos y el cuadro no coinciden."""
    usos = defaultdict(Counter)
    for s in lectura.simbolos:
        if s.circuito and tipos[s.forma] in catalogo().tipos:
            usos[s.circuito][clase(tipos[s.forma])] += 1
    if any("/" not in k for k in usos):  # un mismo circuito rotulado con y sin su tablero
        juntos = defaultdict(Counter)
        for k, v in usos.items():
            juntos[k.split("/")[-1]] += v
        usos = juntos
    # El rótulo de una flecha al tablero puede caer junto a otra salida: solo valen si al menos la mitad de las luces trae el suyo.
    rotuladas = 2 * sum(v["luz"] for v in usos.values()) >= luces
    escritos = rotuladas and sum(v["luz"] > max(1, v["toma"] + v["equipo"]) for v in usos.values())
    vistos = {n for n in (escritos, lectura.luces_en_cuadro) if n}
    n = vistos.pop() if len(vistos) == 1 else None
    return n if n and POR_CIRCUITO[0] <= luces / n <= POR_CIRCUITO[1] else None


def _tableros(p: Proyecto, puestos: list) -> list[Tablero]:
    """Los tableros del plano con el id que traen; si no traen, el de más abajo es el principal."""
    abajo = {n.id: i for i, n in enumerate(p.niveles)}
    principal = p.tableros[0].id, unidades.rotulo(p.tableros[0].id)  # los planos de antes decían T1
    vistos = sorted((x for x in puestos if x[0] == "tablero"), key=lambda x: (x[6] not in principal, abajo[x[1].id]))
    if not vistos:
        return [p.tableros[0].model_copy(update={"posicion": None})]
    (_, n, _, q, giro, *_), *otros = vistos
    return [p.tableros[0].model_copy(update={"nivel_id": n.id, "posicion": q, "rotacion_grados": giro}),
            *(otro_tablero(f"T{i}", x[1].id, x[3], x[4], p.tableros[0].id) for i, x in enumerate(otros, 2))]


def _centro(d: Dispositivo) -> Punto:
    """El centro de lo que dibuja el símbolo, que es lo que da el lector; el de uno de pared no es su punto."""
    s, g = catalogo().tipos[d.tipo].simbolo, math.radians(d.rotacion_grados)
    puntos = [q for x in (*s.lineas, *s.rellenos) for q in zip(x[::2], x[1::2])]
    puntos += [(x + a * r, y + b * r) for x, y, r in s.circulos for a, b in ((-1, -1), (1, 1))]
    a, b, c, e = _union([(*q, *q) for q in puntos])
    x, y = (a + c) / 2, (b + e) / 2
    return d.posicion[0] + x * math.cos(g) - y * math.sin(g), d.posicion[1] + x * math.sin(g) + y * math.cos(g)


def _aparte(p: Proyecto, lectura: LecturaElectrica) -> tuple[list[Nivel], list[Recinto], dict[str, tuple[str, Punto]]]:
    """Las plantas de tomacorrientes, que el programa dibuja al lado de las de luces: se conocen porque sus símbolos están todos corridos lo mismo."""
    donde, niveles, recintos, copias = {s.id: s for s in lectura.simbolos if s.id}, [], [], {}
    for n in p.niveles:
        f, suyos = n.metros_por_unidad.valor, [r for r in p.recintos if r.nivel_id == n.id]
        if not f or not suyos:
            continue
        x0, y0, x1, y1 = _union([Polygon(r.poligono).bounds for r in suyos])
        corridos = [((s.x - n.origen_archivo[0]) * f - c[0], (s.y - n.origen_archivo[1]) * f - c[1])
                    for d in p.dispositivos if d.nivel_id == n.id and (s := donde.get(d.id)) and (c := _centro(d))]
        lejos = [q for q in corridos if abs(q[0]) > x1 - x0 or abs(q[1]) > y1 - y0]
        juntos = max(([o for o in lejos if math.dist(o, q) < 0.05] for q in lejos), key=len, default=[])
        if len(juntos) < 3:
            continue
        dx, dy = (median(v) for v in zip(*juntos))
        otro = n.model_copy(update={"id": f"{n.id}-aparte", "origen_archivo": (n.origen_archivo[0] + dx / f, n.origen_archivo[1] + dy / f)})
        niveles.append(otro)
        recintos += [r.model_copy(update={"id": f"{r.id}-aparte", "nivel_id": otro.id}) for r in suyos]
        copias[otro.id] = n.id, (0.0, 0.0)
    return niveles, recintos, copias


def con_retoques(propuesto: Proyecto, aprobado: Proyecto, lectura: LecturaElectrica, dichos: dict[str, str]) -> Proyecto | None:
    """La instalación aprobada con lo que se cambió después en AutoCAD. None si el archivo no se puede comparar."""
    if len({n.archivo_id for n in aprobado.niveles}) != 1:
        return None
    niveles, recintos, copias = _aparte(aprobado, lectura)
    puestos = _ubicar(lectura, tipos_de(lectura, dichos), [*aprobado.niveles, *niveles], [*aprobado.recintos, *recintos],
                      _paredes([*aprobado.recintos, *recintos], aprobado.aberturas), copias)
    if copias:  # el tablero y el medidor están en las dos plantas: vale el que movieron
        era = {unidades.rotulo(t.id): t.posicion for t in aprobado.tableros if t.posicion} | {d.id: d.posicion for d in aprobado.dispositivos if d.tipo == "medidor"}
        vale = {}
        for x in puestos:
            if x[0] in ("tablero", "medidor") and x[6] in era and (x[6] not in vale or math.dist(x[3], era[x[6]]) > math.dist(vale[x[6]][3], era[x[6]])):
                vale[x[6]] = x
        puestos = [x for x in puestos if vale.get(x[6], x) is x or x[0] not in ("tablero", "medidor")]
    tableros = _tableros(aprobado, puestos) if any(x[0] == "tablero" for x in puestos) else aprobado.tableros
    puestos = [x for x in puestos if x[0] != "tablero"]
    if len(puestos) * 2 < len(aprobado.dispositivos):
        return None  # símbolos explotados o convertidos: no es que los hayan quitado
    antes, finales, nuevos = {d.id: d for d in aprobado.dispositivos}, {}, []
    for x in puestos:
        tipo, n, r, q, giro, altura, id_ = x
        d = antes.get(id_)
        if d is None or id_ in finales or d.tipo != tipo:  # un símbolo copiado en AutoCAD repite el id
            nuevos.append(x)
        elif math.dist(d.posicion, q) <= 0.05 and altura in (None, d.altura_m.valor):
            finales[id_] = d
        else:
            finales[id_] = _dispositivo(id_, tipo, n, r, q, giro, altura if altura is not None else d.altura_m.valor)
    return aprobado.model_copy(update={"dispositivos": [*finales.values(), *(_dispositivo(f"h{i}", *x[:6]) for i, x in enumerate(nuevos))], "tableros": tableros})


def cuentas(casas: list[Casa]) -> list[dict]:
    """Por tipo de cuarto, cuántos tomacorrientes y luces pone el programa y cuántos ponen ustedes, en promedio."""
    suma = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))  # cuarto -> clase -> [cuartos, programa, ustedes]
    for c in casas:
        clases = {clase(t) for t in c.vistos} if c.vistos is not None else {"toma", "luz"}
        por_cuarto = [Counter((d.recinto_id, clase(d.tipo)) for d in p.dispositivos) for p in (c.propuesto, c.final)]
        for r in c.final.recintos:
            for k in ("toma", "luz"):
                if r.tipo.valor and k in clases:
                    x = suma[r.tipo.valor][k]
                    x[0] += 1
                    x[1] += por_cuarto[0][r.id, k]
                    x[2] += por_cuarto[1][r.id, k]
    filas = [{"cuarto": cuarto, "cuartos": max(x[0] for x in v.values()),
              **{k: [round(x[1] / x[0], 1), round(x[2] / x[0], 1)] if (x := v.get(k)) else None for k in ("toma", "luz")}} for cuarto, v in suma.items()]
    return sorted(filas, key=lambda f: (-f["cuartos"], f["cuarto"]))
