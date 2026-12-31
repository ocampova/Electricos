"""Cambios sueltos sobre una instalación, como los pide una persona con palabras: mover, agregar, eliminar o cambiar.

La geometría la pone el código: lo de pared se pega a la pared libre más cercana al punto pedido.
"""
import math
from collections import Counter
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field
from shapely import Point, Polygon

from electricos import unidades
from electricos.diseno.asentar import TABLERO
from electricos.diseno.catalogo import CON_CIRCUITO, catalogo, clase
from electricos.diseno.paredes import Pared, fachada, recinto_de
from electricos.modelo import Dispositivo, Id, Modelo, Proyecto, Punto

SEPARACION = 0.25  # m entre dos cosas de la misma pared
DE_FACHADA = ("toma-exterior", "medidor", "condensadora", "proyector")


class Operacion(Modelo):
    accion: Literal["agregar", "mover", "eliminar", "cambiar"]
    id: Id | None = Field(default=None, max_length=60, description="El dispositivo. T1 es el tablero principal, que solo se puede mover. T2 y los siguientes son de otras plantas. En una casa la persona los conoce como TA, TB…: es el «nombre» de cada tablero. En un edificio, TA es el del apartamento A y TSC el de áreas comunes. En «agregar» puede ser un nombre temporal que empiece con «n».")
    tipo: str | None = Field(default=None, max_length=40, description="Solo en agregar y cambiar.")
    nivel_id: Id | None = Field(default=None, description="La planta. Solo hace falta si hay varias.")
    # MCP entrega listas ya leídas de JSON; el contrato estricto usa tuplas.
    posicion: Annotated[Punto | None, BeforeValidator(lambda v: tuple(v) if isinstance(v, list) else v)] = Field(default=None, description="[x, y] en metros. Lo de pared se pega a la pared más cercana.")
    altura_m: float | None = Field(default=None, ge=0, le=6)
    circuito_id: Id | None = None
    controla: list[Id] | None = Field(default=None, max_length=100, description="Las luces que enciende un apagador.")


class NoSePuede(ValueError):
    pass


class _Estado:
    def __init__(self, p: Proyecto):
        self.p = p
        self.piezas = {d.id: dict(id=d.id, nivel_id=d.nivel_id, tipo=d.tipo, posicion=d.posicion, rotacion_grados=d.rotacion_grados, altura_m=d.altura_m.valor,
                                  circuito_id=d.circuito_id, controla=list(d.controla)) for d in p.dispositivos}
        self.tableros = {t.id: dict(id=t.id, nivel_id=t.nivel_id, posicion=t.posicion, rotacion_grados=t.rotacion_grados) for t in p.tableros if t.posicion and t.id != unidades.PANEL}
        self.nombres: dict[str, str] = {}

    def nuevo_id(self) -> str:
        return next(i for k in range(1, 10_000) if (i := f"A{k}") not in self.piezas)

    def nivel(self, pedido: str | None, actual: str | None) -> str:
        n = pedido or actual or (self.p.niveles[0].id if len(self.p.niveles) == 1 else None)
        if n not in {x.id for x in self.p.niveles}:
            raise NoSePuede("falta una planta válida en nivel_id")
        return n

    def ubicar(self, tipo: str, nivel: str, q: Punto, propio: str | None = None) -> dict:
        recintos = [r for r in self.p.recintos if r.nivel_id == nivel]
        if not recintos or min(Polygon(r.poligono).distance(Point(q)) for r in recintos) > 20:
            raise NoSePuede("el punto está fuera de la casa")
        if not catalogo().tipos[tipo].muro:
            return dict(nivel_id=nivel, posicion=(round(q[0], 3), round(q[1], 3)), rotacion_grados=0.0)
        aberturas, r = [a for a in self.p.aberturas if a.nivel_id == nivel], recinto_de(q, recintos)
        adentro = [x for x in recintos if not x.exterior.valor]
        por_fuera = tipo in DE_FACHADA or (tipo == "luz-pared" and (r is None or r.exterior.valor))
        if por_fuera and adentro:
            w = fachada(adentro, aberturas)
        else:
            w = Pared(Polygon((r or min(recintos, key=lambda x: Polygon(x.poligono).distance(Point(q)))).poligono), aberturas)
        s = w.lugar(q)
        otras = [x["posicion"] for x in self.piezas.values() if x["nivel_id"] == nivel and x["id"] != propio and catalogo().tipos[x["tipo"]].muro]
        cabe = lambda t: w.libre(t, 0.1) and all(math.dist(w.punto(t)[0], o) >= SEPARACION for o in otras)  # noqa: E731
        s = next((t for k in range(40) if cabe(t := w.lejos_de_esquinas(s + (k + 1) // 2 * 0.1 * (-1) ** k))), s)
        posicion, giro = w.punto(s)
        return dict(nivel_id=nivel, posicion=posicion, rotacion_grados=giro)

    def circuito(self, tipo: str, pedido: str | None, lugar: dict) -> str | None:
        """El pedido, o el de lo más parecido que haya cerca."""
        if clase(tipo) not in CON_CIRCUITO:
            return None
        volts = {c.id: c.volts for c in self.p.circuitos}
        if pedido:
            if pedido not in volts:
                raise NoSePuede(f"el circuito {pedido} no existe")
            if catalogo().tipos[tipo].volts and volts[pedido] != catalogo().tipos[tipo].volts:
                raise NoSePuede(f"el circuito {pedido} es de {volts[pedido]} V")
            return pedido
        recintos = [r for r in self.p.recintos if r.nivel_id == lugar["nivel_id"]]
        cuarto = lambda q: getattr(recinto_de(q, recintos), "id", None)  # noqa: E731
        aqui = cuarto(lugar["posicion"])
        unidad = {r.id: r.unidad.valor for r in recintos}.get(aqui)
        iguales = [x for x in self.piezas.values() if x["circuito_id"] and (unidad is None or unidades.de_circuito(x["circuito_id"]) == unidad) and clase(x["tipo"]) == clase(tipo) and x["nivel_id"] == lugar["nivel_id"]
                   and (not catalogo().tipos[tipo].volts or volts[x["circuito_id"]] == catalogo().tipos[tipo].volts)]
        mejor = min(iguales, key=lambda x: (cuarto(x["posicion"]) != aqui, math.dist(x["posicion"], lugar["posicion"])), default=None)
        if mejor is None or clase(tipo) == "equipo":
            raise NoSePuede("diga el circuito en circuito_id")
        return mejor["circuito_id"]

    def luces(self, ids: list[str]) -> list[str]:
        ids = [self.nombres.get(i, i) for i in ids]
        for i in ids:
            if i not in self.piezas or clase(self.piezas[i]["tipo"]) != "luz":
                raise NoSePuede(f"{i} no es una luz")
        return list(dict.fromkeys(ids))

    def hacer(self, o: Operacion) -> None:
        propios = {t.id for t in self.p.tableros if t.alimentado_por in (None, unidades.PANEL)}  # el de la casa o el de cada apartamento
        if o.accion == "agregar" and o.tipo == TABLERO:
            nivel = self.nivel(o.nivel_id, None)
            if not o.posicion:
                raise NoSePuede("para agregar hacen falta tipo y posicion")
            r = recinto_de(o.posicion, [r for r in self.p.recintos if r.nivel_id == nivel])
            u = r.unidad.valor if r else None
            suyos = {i: t for i, t in self.tableros.items() if unidades.de_tablero(i) == u}
            if not propios & suyos.keys() or any(t["nivel_id"] == nivel for t in suyos.values()):
                raise NoSePuede("esa planta ya tiene tablero, o falta ubicar el principal")
            id_ = unidades.otro_id(u, self.tableros)
            self.tableros[id_] = {"id": id_, **self.ubicar(TABLERO, nivel, o.posicion)}
            if o.id:
                self.nombres[o.id] = id_
            return
        tipos = {k for k in catalogo().tipos if k != TABLERO}
        if o.tipo is not None and o.tipo not in tipos:
            raise NoSePuede(f"el tipo {o.tipo} no existe")
        if o.accion == "agregar":
            if not o.tipo or not o.posicion:
                raise NoSePuede("para agregar hacen falta tipo y posicion")
            lugar = self.ubicar(o.tipo, self.nivel(o.nivel_id, None), o.posicion)
            altura = catalogo().tipos[o.tipo].altura_m if o.altura_m is None else o.altura_m
            pieza = dict(id=self.nuevo_id(), tipo=o.tipo, **lugar, altura_m=altura, circuito_id=self.circuito(o.tipo, o.circuito_id, lugar),
                         controla=self.luces(o.controla or []) if clase(o.tipo) == "apagador" else [])
            self.piezas[pieza["id"]] = pieza
            if o.id:
                self.nombres[o.id] = pieza["id"]
            return
        id_ = self.nombres.get(o.id, o.id)
        if id_ in (*propios, TABLERO, *self.tableros):
            if id_ == TABLERO and len(propios) > 1:
                raise NoSePuede("diga de cuál apartamento es el tablero")
            if id_ == unidades.PANEL:
                raise NoSePuede("el panel de medidores se mueve con el medidor")
            id_ = next(iter(propios)) if id_ == TABLERO else id_
            if o.accion == "eliminar" and id_ not in propios:
                del self.tableros[id_]
                return
            if o.accion != "mover" or not o.posicion:
                raise NoSePuede("un tablero solo se puede mover, y hace falta posicion")
            self.tableros[id_] = {"id": id_, **self.ubicar(TABLERO, self.nivel(o.nivel_id, self.tableros.get(id_, {}).get("nivel_id")), o.posicion)}
            return
        if (d := self.piezas.get(id_)) is None:
            raise NoSePuede(f"no hay ningún dispositivo {o.id}")
        if o.accion == "eliminar":
            del self.piezas[id_]
            for x in self.piezas.values():
                x["controla"] = [i for i in x["controla"] if i != id_]
            return
        if o.accion == "mover" and not o.posicion:
            raise NoSePuede("para mover hace falta posicion")
        nuevo = {**d}
        if o.tipo and o.tipo != d["tipo"]:
            nuevo |= dict(tipo=o.tipo, altura_m=catalogo().tipos[o.tipo].altura_m, controla=d["controla"] if clase(o.tipo) == "apagador" else [])
        muro = catalogo().tipos[nuevo["tipo"]].muro != catalogo().tipos[d["tipo"]].muro
        if o.posicion or muro:
            nuevo |= self.ubicar(nuevo["tipo"], self.nivel(o.nivel_id, d["nivel_id"]), o.posicion or d["posicion"], id_)
        if o.altura_m is not None:
            nuevo["altura_m"] = o.altura_m
        if o.controla is not None:
            if clase(nuevo["tipo"]) != "apagador":
                raise NoSePuede("solo un apagador controla luces")
            nuevo["controla"] = self.luces(o.controla)
        if o.circuito_id or clase(nuevo["tipo"]) != clase(d["tipo"]):
            nuevo["circuito_id"] = self.circuito(nuevo["tipo"], o.circuito_id, nuevo)
        self.piezas[id_] = nuevo


def aplicar(p: Proyecto, operaciones: list[Operacion]) -> tuple[dict, list[str]]:
    """El estado completo que resulta, en la forma que guarda la web, y los errores. Con errores no se debe guardar."""
    e, errores = _Estado(p), []
    for i, o in enumerate(operaciones, 1):
        try:
            e.hacer(o)
        except NoSePuede as x:
            errores.append(f"Operación {i}: {x}")
    return {"dispositivos": list(e.piezas.values()), "tableros": list(e.tableros.values())}, errores


def contar(antes: list[Dispositivo], despues: list[Dispositivo]) -> dict[str, int]:
    """Qué cambió, contado por el código y no por el asistente."""
    a, b = {d.id: d for d in antes}, {d.id: d for d in despues}
    c = Counter(agregados=len(b.keys() - a.keys()), eliminados=len(a.keys() - b.keys()))
    for i in a.keys() & b.keys():
        x, y = a[i], b[i]
        if (x.posicion, x.nivel_id) != (y.posicion, y.nivel_id):
            c["movidos"] += 1
        elif (x.tipo, x.altura_m.valor, x.circuito_id, x.controla) != (y.tipo, y.altura_m.valor, y.circuito_id, y.controla):
            c["cambiados"] += 1
    return {k: c[k] for k in ("agregados", "movidos", "cambiados", "eliminados")}
