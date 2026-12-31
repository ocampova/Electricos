"""Costumbres que un equipo de trabajo le enseña al programa con sus correcciones.

Solo cambia dónde y cuánto se propone. No toca reglas, cálculos ni protecciones. Cada sugerencia nace de lo que se repitió
en varias casas, y se mide contra esas mismas casas antes de ofrecerla a una persona.
"""
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass

from pydantic import Field
from shapely import Polygon

from electricos.calc.base import area_por_planta
from electricos.calc.reglas import cargar
from electricos.diseno.catalogo import catalogo
from electricos.modelo import Modelo, Proyecto

MIN_CASAS = 3  # menos es casualidad
MAX_MEDIDAS = 16  # casas en las que se prueba cada sugerencia: con más, la página tardaría
MIN_PARTE = 0.6  # de las casas donde pudo pasar
CERCA = 0.6  # m: un dispositivo a esta distancia es el mismo
LIBRES = ("toma-tv", "telecom", "luz-pared")  # lo que se puede dejar de proponer; un tomacorriente que pide la norma, nunca
DE_CIELO = ("luz", "spot", "spot-pequeno", "colgante")  # para aprender cuántas van, da lo mismo cuál es
SIN_REPETIR = (*DE_CIELO, "extractor", "proyector", "toma-extractor", "evaporadora", "condensadora", "apagador", "apagador-3v", "medidor", "tablero", "caja-telecom", "salida-equipo", "toma-240", "detector-humo")


class Criterios(Modelo):
    """Vacío es la propuesta original del programa."""

    alturas: dict[str, float] = Field(default_factory=dict, description="Altura de montaje por tipo de dispositivo, en metros.")
    luces_cada_m: dict[str, float] = Field(default_factory=dict, description="Separación entre luces de cielo por tipo de cuarto.")
    quitar: dict[str, list[str]] = Field(default_factory=dict, description="Por tipo de cuarto, lo que no se propone.")
    agregar: dict[str, dict[str, int]] = Field(default_factory=dict, description="Por tipo de cuarto, lo que se agrega y cuánto.")
    tablero: str | None = Field(default=None, description="El tipo de cuarto preferido para el tablero.")
    luces_por_circuito: int | None = Field(default=None, ge=4, le=40, description="Cuántas luces lleva cada circuito, más o menos.")
    un_tablero: bool = Field(default=False, description="No proponer otro tablero en las plantas altas.")


@dataclass(frozen=True)
class Casa:
    """Lo que propone el programa y lo que hizo la persona."""

    id: str
    propuesto: Proyecto
    final: Proyecto
    # En un plano ya hecho, los tipos de símbolo que aparecen: lo que no se dibuja ahí no se puede opinar. None: todos.
    vistos: frozenset[str] | None = None
    # Los circuitos de luces que dice ese plano, si se pudieron leer.
    circuitos_luz: int | None = None
    # Un plano del que solo se supo a qué altura va cada cosa. None: la casa se leyó completa.
    alturas: dict[str, float] | None = None

    @property
    def de_luz(self) -> int | None:
        return self.circuitos_luz if self.vistos is not None else _de_luz(self.final)


@dataclass(frozen=True)
class Sugerencia:
    clave: str
    dato: dict
    criterios: Criterios
    veces: int
    de: int
    antes: float = 0
    despues: float = 0

    @property
    def huella(self) -> str:
        return hashlib.sha256(json.dumps([self.clave, self.criterios.model_dump()], sort_keys=True).encode()).hexdigest()[:16]


def _de_luz(p: Proyecto) -> int:
    return sum(c.uso == "iluminacion" for c in p.circuitos)


def _cuartos(p: Proyecto) -> dict[str, tuple[str | None, float]]:
    return {r.id: (r.tipo.valor, Polygon(r.poligono).area) for r in p.recintos}


def _votos(c: Casa) -> dict[str, tuple[bool, object]]:
    """Por cada costumbre que se pudo ver en la casa: si la persona la cambió y a qué."""
    if c.alturas is not None:
        return {f"altura:{t}": (abs(h - habitual) > 0.01, h) for t, h in c.alturas.items() if (habitual := catalogo().tipos[t].altura_m)}
    votos, cuartos = {}, _cuartos(c.final)
    antes, despues = {d.id: d for d in c.propuesto.dispositivos}, {d.id: d for d in c.final.dispositivos}
    sabe = lambda tipo: c.vistos is None or tipo in c.vistos  # noqa: E731
    tipo_de = lambda d: cuartos.get(d.recinto_id, (None, 0))[0]  # noqa: E731

    alturas = defaultdict(list)
    for i, d in antes.items():
        f = despues.get(i)
        if f and f.tipo == d.tipo and catalogo().tipos[d.tipo].muro and f.altura_m.valor is not None and d.altura_m.valor is not None:
            alturas[d.tipo].append((d.altura_m.valor, f.altura_m.valor))
    for tipo, pares in alturas.items():
        cambio = sum(abs(a - b) > 0.01 for a, b in pares) * 2 > len(pares)
        votos[f"altura:{tipo}"] = cambio, statistics.median(b for _, b in pares)

    por_cuarto = {k: defaultdict(Counter) for k in ("antes", "despues", "nuevos")}
    for k, ds in (("antes", antes.values()), ("despues", despues.values()), ("nuevos", [d for i, d in despues.items() if i not in antes and d.procedencia.metodo not in ("equipo", "detectores-humo")])):
        for d in ds:
            por_cuarto[k][d.recinto_id][d.tipo] += 1
    de_tipo = defaultdict(list)
    for id_, (tipo, area) in cuartos.items():
        if tipo:
            de_tipo[tipo].append((id_, area))
    for cuarto, lista in de_tipo.items():
        n0, n1 = (sum(por_cuarto[k][i][t] for i, _ in lista for t in DE_CIELO) for k in ("antes", "despues"))
        if n0 and n1:
            votos[f"luces:{cuarto}"] = n0 != n1, math.sqrt(sum(a for _, a in lista) / n1)
        for tipo in LIBRES:
            if not sabe(tipo):
                continue
            if habia := sum(por_cuarto["antes"][i][tipo] for i, _ in lista):
                quedan = sum(d.tipo == tipo and tipo_de(d) == cuarto for d in despues.values())
                votos[f"quitar:{cuarto}:{tipo}"] = habia > 0 and quedan == 0, True
        for tipo in catalogo().tipos:
            if tipo not in SIN_REPETIR and sabe(tipo):
                n = [por_cuarto["nuevos"][i][tipo] for i, _ in lista]
                votos[f"agregar:{cuarto}:{tipo}"] = sum(map(bool, n)) * 2 > len(n), max(1, round(statistics.median([x for x in n if x] or [1])))

    a, b = ((p.tableros[0].posicion, p.tableros[0].nivel_id) if p.tableros else (None, None) for p in (c.propuesto, c.final))
    if a[0] and b[0]:
        from electricos.diseno.paredes import recinto_de
        ra, rb = (recinto_de(t[0], [r for r in p.recintos if r.nivel_id == t[1]]) for p, t in ((c.propuesto, a), (c.final, b)))
        if rb and rb.tipo.valor:
            votos["tablero"] = not ra or ra.tipo.valor != rb.tipo.valor, rb.tipo.valor
    # Con un solo circuito en las dos no se sabe cuántas luces más le habrían puesto.
    if (n := c.de_luz) and max(n, m := _de_luz(c.propuesto)) > 1:
        votos["circuitos"] = n != m, sum(catalogo().tipos[d.tipo].clase == "luz" for d in c.final.dispositivos) / n
    if a[0] and sabe("tablero"):
        # Solo opina una casa con una planta alta tan grande como para llevar el suyo.
        areas, desde = area_por_planta(c.final), cargar().valor("criterio-tableros", "planta_desde_m2")
        if grandes := {n.id for n in c.final.niveles if n.id != b[1] and areas.get(n.id, 0) >= desde}:
            votos["tableros"] = not grandes & {t.nivel_id for t in c.final.tableros if t.posicion}, True
    return votos


def _con(base: Criterios, clave: str, valores: list) -> tuple[Criterios, dict] | None:
    """Los criterios con esa costumbre. None si las personas no coinciden en el valor."""
    que, *partes = clave.split(":")
    c = base.model_copy(deep=True)
    if que in ("altura", "luces"):
        medio = statistics.median(valores)
        paso, margen = (0.05, 0.1) if que == "altura" else (0.1, 0.35)
        if sum(abs(v - medio) <= margen for v in valores) < len(valores) * MIN_PARTE:
            return None
        valor = round(round(medio / paso) * paso, 2)
        (c.alturas if que == "altura" else c.luces_cada_m)[partes[0]] = valor
        return c, {"tipo" if que == "altura" else "cuarto": partes[0], "valor": valor}
    if que == "tablero":
        c.tablero, n = Counter(valores).most_common(1)[0]
        return (c, {"cuarto": c.tablero}) if n >= len(valores) * MIN_PARTE else None
    if que == "circuitos":
        medio = statistics.median(valores)
        if sum(abs(v - medio) <= 0.25 * medio for v in valores) < len(valores) * MIN_PARTE:
            return None
        c.luces_por_circuito = min(40, max(4, round(medio)))
        return c, {"valor": c.luces_por_circuito}
    if que == "tableros":
        c.un_tablero = True
        return c, {}
    cuarto, tipo = partes
    if que == "quitar":
        c.quitar[cuarto] = sorted({*c.quitar.get(cuarto, []), tipo})
        return c, {"cuarto": cuarto, "tipo": tipo}
    n = round(statistics.median(valores))
    c.agregar[cuarto] = {**c.agregar.get(cuarto, {}), tipo: n}
    return c, {"cuarto": cuarto, "tipo": tipo, "valor": n}


def diferencia(propuesto: Proyecto, final: Proyecto) -> float:
    """Cuánto habría que corregir. Lo que falta o sobra vale 1; lo que está en el cuarto pero en otro lugar o altura, 0,5."""
    total, grupos = 0.0, defaultdict(lambda: ([], []))
    for i, p in enumerate((propuesto, final)):
        for d in p.dispositivos:
            grupos[d.nivel_id, d.recinto_id, "luz" if d.tipo in DE_CIELO else d.tipo][i].append(d)
    for a, b in grupos.values():
        libres = list(b)
        lejos = 0
        for d in a:
            f = min(libres, key=lambda x: math.dist(x.posicion, d.posicion), default=None)
            if f and math.dist(f.posicion, d.posicion) <= CERCA:
                libres.remove(f)
                total += 0.5 * ((f.altura_m.valor or 0) != (d.altura_m.valor or 0))
            else:
                lejos += 1
        movidos = min(lejos, len(libres))
        total += 0.5 * movidos + (lejos - movidos) + (len(libres) - movidos)
    ta, tb = (p.tableros[0].posicion if p.tableros else None for p in (propuesto, final))
    otros = [sum(bool(t.posicion) for t in p.tableros[1:]) for p in (propuesto, final)]
    return total + 0.5 * bool(ta and tb and math.dist(ta, tb) > CERCA) + abs(otros[0] - otros[1])


def _medir(casas: list[Casa], c: Criterios) -> tuple[list[float], int]:
    """Lo que habría que corregir en cada casa con esos criterios, y cuántos avisos de reglas quedarían."""
    from electricos.diseno.propuesta import proponer
    from electricos.diseno.revisar import revisar
    costos, avisos = [], 0
    for x in casas:
        if x.alturas is not None:
            costos.append(0.5 * sum(abs(h - (c.alturas.get(t) or catalogo().tipos[t].altura_m or h)) > 0.05 for t, h in x.alturas.items()))
            continue
        p = Proyecto(**proponer({k: getattr(x.final, k) for k in Proyecto.model_fields}, c))
        costos.append(diferencia(p, x.final) + (abs(_de_luz(p) - x.de_luz) if x.de_luz else 0))
        avisos += sum(h["bloquea"] or bool(h["regla"]) for h in revisar(p))
    return costos, avisos


def sugerir(casas: list[Casa], actuales: Criterios, descartadas: dict[str, int] | None = None) -> list[Sugerencia]:
    """Los cambios que se repiten y de verdad mejoran la propuesta. `descartadas` dice con cuántas casas se rechazó cada uno."""
    if len(casas) < MIN_CASAS:
        return []
    votos = defaultdict(list)
    for c in casas:
        for clave, v in _votos(c).items():
            votos[clave].append(v)
    candidatas = []
    for clave, vs in votos.items():
        si = [valor for cambio, valor in vs if cambio]
        if len(si) >= max(MIN_CASAS, len(vs) * MIN_PARTE) and len(si) > (descartadas or {}).get(clave, 0) and (r := _con(actuales, clave, si)):
            if r[0] != actuales:
                candidatas.append(Sugerencia(clave, r[1], r[0], len(si), len(vs)))
    candidatas = sorted(candidatas, key=lambda s: (-s.veces, s.clave))[:8]
    if not candidatas:
        return []
    casas = casas[:MAX_MEDIDAS]
    base, avisos = _medir(casas, actuales)
    listas = []
    for s in candidatas:
        costos, nuevos = _medir(casas, s.criterios)
        # Debe corregirse menos en total, en más casas de las que empeora, y sin dejar un aviso de norma que antes no estaba.
        mejoran, empeoran = (sum((b - c) * signo > 0 for b, c in zip(base, costos)) for signo in (1, -1))
        if sum(costos) < sum(base) and mejoran > empeoran and nuevos <= avisos:
            listas.append(Sugerencia(s.clave, s.dato, s.criterios, s.veces, s.de, sum(base), sum(costos)))
    return listas


def describir(c: Criterios) -> list[dict]:
    """Lo aprendido, una línea por costumbre. La web le pone palabras."""
    return ([{"que": "altura", "tipo": k, "valor": v} for k, v in sorted(c.alturas.items())]
            + [{"que": "luces", "cuarto": k, "valor": v} for k, v in sorted(c.luces_cada_m.items())]
            + [{"que": "quitar", "cuarto": k, "tipo": t} for k, v in sorted(c.quitar.items()) for t in v]
            + [{"que": "agregar", "cuarto": k, "tipo": t, "valor": n} for k, v in sorted(c.agregar.items()) for t, n in sorted(v.items())]
            + ([{"que": "circuitos", "valor": c.luces_por_circuito}] if c.luces_por_circuito else [])
            + ([{"que": "tablero", "cuarto": c.tablero}] if c.tablero else []) + ([{"que": "tableros"}] if c.un_tablero else []))


def separacion_luces(c: Criterios, cuarto: str | None, afuera: bool) -> float:
    return c.luces_cada_m.get(cuarto) or cargar().valor("criterio-luces", "afuera_cada_m" if afuera else "cada_m")


def aplicar(pr, c: Criterios) -> None:
    """Quita y agrega sobre una propuesta ya ubicada, antes de repartir los circuitos."""
    tipos = {r.id: r.tipo.valor for r in pr.p.recintos}
    pr.salida = [d for d in pr.salida if d.tipo not in c.quitar.get(tipos.get(d.recinto_id), ())]
    for cuarto, cosas in c.agregar.items():
        for r in pr.recintos(cuarto):
            for tipo, n in cosas.items():
                if tipo not in catalogo().tipos:
                    continue
                for i in range(n):
                    if catalogo().tipos[tipo].muro:
                        a, b = max(pr.paredes[r.id].tramos(ventanas=True) or [(0, 0)], key=lambda t: t[1] - t[0])
                        pr.en_pared(tipo, r, a + (b - a) * (i + 1) / (n + 1), "costumbre")
                    else:
                        q = Polygon(r.poligono).representative_point()
                        pr.poner(tipo, r.nivel_id, (round(q.x, 3), round(q.y, 3)), 0, r, "costumbre")
