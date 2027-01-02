"""Primera ubicación de tomacorrientes, luces, apagadores, equipos y tablero, con criterios fijos.

Es un punto de partida para que una persona lo corrija. No decide nada que no se pueda explicar con una regla.
"""
import math
from collections import Counter, defaultdict
from types import SimpleNamespace

import shapely
from shapely import LineString, Point, Polygon

from electricos import unidades
from electricos.calc.base import PREVISTA, area_por_planta, dormitorios
from electricos.calc.reglas import cargar
from electricos.diseno.asentar import _es_opcional, asentar, circuitos_de, otro_tablero
from electricos.diseno.catalogo import catalogo, clase
from electricos.diseno.control import grupo_de
from electricos.diseno.criterios import Criterios, aplicar, separacion_luces
from electricos.diseno.edificio import calcar, copia, devolver, es_edificio, recortar
from electricos.diseno.paredes import Pared, fachada
from electricos.modelo import Abertura, Circuito, Dato, Dispositivo, NoNegativo, Procedencia, Proyecto, Punto, Recinto

EMERGENCIA = "luz-emergencia"
JUNTOS = 0.55  # m: dos apagadores a esta distancia son uno doble o triple
JUNTO = 0.2  # m entre el marco de la puerta y el apagador
APARTE = 0.24  # m entre dos símbolos vecinos
SIN_EQUIPO = ("general", "iluminacion", "humo", "tomas-cocina", "bano", "lavanderia", "exteriores")  # circuitos que no son de un aparato
SOCIALES = ("sala", "sala-comedor", "sala-tv", "comedor", "cocina", "desayunador", "pasillo")
# De dónde se entra a un cuarto: el apagador va en la primera puerta que coincida.
ENTRADAS = ("pasillo", "sala", "sala-comedor", "sala-tv", "comedor", "desayunador", "gradas", "cocina", "oficina", "dormitorio", "cuarto-pilas")
ANGOSTO_M = 1.4  # una parte de un cuarto más angosta que esto es un rincón
VESTIBULO_M2 = 0.7
PARA_TABLERO = ("cuarto-pilas", "pasillo", "cocina", "bodega", "cochera", "cuarto-maquinas", "oficina", "sala", "sala-comedor", "sala-tv", "comedor", "dormitorio")
# Dónde va un equipo cuando la persona no dijo en qué cuarto. Mueble del plano que lo ubica mejor.
LUGARES = {"cocina": (("cocina",), "cocina"), "horno": (("cocina",), "cocina"), "extractor": (("cocina",), "cocina"),
           "refrigeradora": (("cocina",), "refrigeradora"), "congelador": (("cocina", "cuarto-pilas"), None), "microondas": (("cocina",), None),
           "lavaplatos": (("cocina",), "fregadero"), "triturador": (("cocina",), "fregadero"),
           "secadora": (("cuarto-pilas",), "secadora"), "lavadora": (("cuarto-pilas",), "lavadora"),
           "calentador": (("cuarto-pilas", "cuarto-maquinas", "bodega", "bano"), None), "calentador-paso": (("bano",), "ducha"),
           "ducha-electrica": (("bano",), "ducha"), "tanque-agua-caliente": (("cuarto-pilas", "cuarto-maquinas", "bodega"), None),
           "bomba-agua": (("cuarto-maquinas", "cuarto-pilas", "patio"), None), "porton": (("cochera",), None), "cargador": (("cochera",), None),
           "aire-acondicionado": (("dormitorio",), None)}
CON_ENCHUFE = ("cocina", "horno", "secadora", "cargador", "refrigeradora", "congelador", "microondas", "lavadora")


def _sigue(a: tuple, b: tuple) -> bool:
    """Si dos lados del contorno son la misma pared: igual dirección, sin escalón y uno seguido del otro."""
    (_, la, (ax, ay), (ux, uy)), (_, lb, (bx, by), (vx, vy)) = a, b
    lo_largo, aparte = (bx - ax) * ux + (by - ay) * uy, (bx - ax) * -uy + (by - ay) * ux
    return ux * vx + uy * vy > 0.99 and abs(aparte) <= 0.15 and -0.3 <= lo_largo + lb and lo_largo <= la + 0.3


class Proponente:
    def __init__(self, p, usados: set[str] = frozenset(), criterios: Criterios | None = None):
        """`p` tiene los campos de un proyecto. `usados` son ids que no se pueden repetir."""
        self.p, self.r, self.criterios = p, cargar(), criterios or Criterios()
        self.salida: list[Dispositivo] = []
        self.ocupados: dict[str, list[Punto]] = defaultdict(list)
        for d in p.dispositivos:
            self.ocupados[d.nivel_id].append(d.posicion)
        self.unidad, self.ajenas = getattr(p, "unidad", None), getattr(p, "ajenas", set())  # en un edificio: cuál es y qué puertas dan a otra
        self._usados, self._n = set(usados), 0
        self.tableros: dict[str, tuple[Punto, float]] = {}  # por planta; el principal va de primero
        self.paredes, self.fachadas = {}, {}
        for n in p.niveles:
            suyas = [a for a in p.aberturas if a.nivel_id == n.id]
            for r in p.recintos:
                if r.nivel_id == n.id:
                    self.paredes[r.id] = Pared(Polygon(r.poligono), suyas)
            self.fachadas[n.id] = fachada([r for r in p.recintos if r.nivel_id == n.id and not r.exterior.valor], suyas)
        # Una cocina abierta a la sala es también la cocina.
        self.cocinas = {r.id for r in p.recintos if r.tipo.valor == "cocina"} or {
            r.id for r in p.recintos if r.tipo.valor in ("sala-comedor", "comedor", "sala", "desayunador") and self.mueble(r, "cocina", "fregadero")} or {
            r.id for r in self.recintos("sala-comedor")[:1]}
        self.lados: dict[str, list[Recinto]] = {a.id: [] for a in p.aberturas}  # recintos que une cada abertura
        for r in p.recintos:
            for h in self.paredes[r.id].huecos:
                self.lados[h.abertura.id].append(r)

    # --- Piezas ---

    def _id(self) -> str:
        while True:
            self._n += 1
            if (id_ := f"D{self.unidad or ''}{self._n}") not in self._usados:
                return id_

    def poner(self, tipo: str, nivel: str, punto: Punto, giro: float, recinto: Recinto | None, metodo: str, circuito: str | None = None,
              controla: list[str] = (), altura: float | None = None) -> Dispositivo:
        altura = altura or self.criterios.alturas.get(tipo) or catalogo().tipos[tipo].altura_m
        d = Dispositivo(
            id=self._id(), nivel_id=nivel, tipo=tipo, existente=False, posicion=punto, rotacion_grados=giro, recinto_id=recinto and recinto.id,
            altura_m=Dato[NoNegativo](valor=altura, estado="revisar" if altura is None else "propuesto", origen="altura habitual" if altura else "sin definir"),
            circuito_id=circuito, controla=list(controla), procedencia=Procedencia(origen="propuesto", confianza=None, metodo=metodo))
        self.salida.append(d)
        self.ocupados[nivel].append(punto)
        return d

    def _desocupado(self, nivel: str, q: Punto) -> bool:
        return all(math.dist(q, o) >= APARTE for o in self.ocupados[nivel])

    def en_pared(self, tipo: str, r: Recinto | None, s: float, metodo: str, circuito: str | None = None, pared: Pared | None = None,
                 nivel: str | None = None, controla: list[str] = (), altura: float | None = None) -> Dispositivo:
        """En el lugar libre más cercano a `s`."""
        w, nivel = pared or self.paredes[r.id], nivel or r.nivel_id
        for k in range(24):
            t = w.lejos_de_esquinas(s + (k + 1) // 2 * 0.25 * (-1) ** k)
            punto, giro = w.punto(t)
            if w.libre(t) and self._desocupado(nivel, punto) and not (tipo.startswith("toma") and r and self._en_ducha(r, punto)):
                break
        return self.poner(tipo, nivel, punto, giro, r, metodo, circuito, controla, altura)

    def mueble(self, r: Recinto, *tipos: str | None) -> Punto | None:
        return next((m.posicion for t in tipos for m in self.p.muebles if m.recinto_id == r.id and m.tipo == t), None)

    def _en_ducha(self, r: Recinto, q: Punto) -> bool:
        ducha = self.mueble(r, "ducha")
        return ducha is not None and math.dist(ducha, q) < self.r.valor("tomas-lugares", "ducha_a_m")

    def lavatorio(self, r: Recinto) -> float:
        """El lugar de la pared del lavatorio. Si el plano no lo muestra, junto a la puerta: lo más lejos de la ducha."""
        w = self.paredes[r.id]
        if q := self.mueble(r, "lavatorio"):
            return w.lugar(q)
        return self.junto_a(r, puertas[0]) if (puertas := self.entrada(r)) else self.mayor_tramo(r)

    def mayor_tramo(self, r: Recinto) -> float:
        a, b = max(self.paredes[r.id].tramos(ventanas=True) or [(0, 0)], key=lambda t: t[1] - t[0])
        return (a + b) / 2

    def enfrente(self, r: Recinto) -> float | None:
        """El lugar de la pared que mira quien está en el sofá o en la cama: ahí va el televisor que el plano no dibuja."""
        w = self.paredes[r.id]
        for tipo, centro in (("sofa", 0.45), ("cama", 1.0)):  # m del centro del mueble a la pared donde se apoya
            q = self.mueble(r, tipo)
            if q is None:
                continue
            lados = [((q[0] - ax) * -uy + (q[1] - ay) * ux, s + t, (-uy, ux)) for s, largo, (ax, ay), (ux, uy) in w.lados
                     if 0 <= (t := (q[0] - ax) * ux + (q[1] - ay) * uy) <= largo]
            lados = [x for x in lados if x[0] > 0]
            if not lados:
                continue
            _, _, (nx, ny) = min(lados, key=lambda x: (abs(x[0] - centro), x[1]))
            cruces = shapely.intersection(w.anillo, LineString([q, (q[0] + nx * 50, q[1] + ny * 50)]))
            if cruces.is_empty:
                continue
            s = w.lugar(min(shapely.get_coordinates(cruces).tolist(), key=lambda c: math.dist(c, q)))
            cerca = [min(max(x, a + 0.3), b - 0.3) for a, b in w.tramos(ventanas=True) if b - a >= 0.6 for x in (s, s + w.largo)]
            return min(cerca, key=lambda x: math.dist(w.punto(x)[0], w.punto(s)[0]), default=s)
        return None

    def recintos(self, *tipos: str) -> list[Recinto]:
        return [r for t in tipos for r in self.p.recintos if r.tipo.valor == t]

    def otro_lado(self, a: Abertura, r: Recinto) -> Recinto | None:
        return next((x for x in self.lados[a.id] if x.id != r.id), None)

    # --- Tomacorrientes ---

    def _seguidas(self, r: Recinto, tramos: list[tuple[float, float]], tipo: str = "toma") -> None:
        reg = self.r.por_id["tomas-paredes"].parametros
        for t in tramos:
            if t[1] - t[0] >= reg["tramo_min_m"]:
                for s in self.paredes[r.id].repartir(t, reg["alcance_m"]):
                    punto, giro = self.paredes[r.id].punto(s)
                    self.poner(tipo, r.nivel_id, punto, giro, r, "tomas-paredes")

    def tomas(self) -> None:
        lugares = self.r.por_id["tomas-lugares"].parametros
        for r in self.p.recintos:
            w, tipo = self.paredes[r.id], r.tipo.valor
            if r.id in self.cocinas:
                self._cocina(r)
            elif tipo in self.r.valor("tomas-paredes", "recintos"):
                self._seguidas(r, w.tramos())
            elif tipo == "bano":
                s, otros = self.lavatorio(r), [q for t in ("ducha", "inodoro") if (q := self.mueble(r, t))]
                lados = sorted((s + 0.4, s - 0.4), key=lambda x: (not w.libre(x), -min((math.dist(w.punto(x)[0], q) for q in otros), default=0)))
                self.en_pared("toma-alta", r, lados[0], "tomas-lugares")
            elif tipo == "cuarto-pilas":
                q = self.mueble(r, "lavadora", "pila")
                self.en_pared("toma-alta", r, w.lugar(q) if q else self.mayor_tramo(r), "tomas-lugares")
            elif tipo == "cochera":
                autos = sum(m.recinto_id == r.id and m.tipo == "vehiculo" for m in self.p.muebles)
                a, b = max(w.tramos(ventanas=True) or [(0, 0)], key=lambda t: t[1] - t[0])
                for i in range(n := max(1, autos)):
                    self.en_pared("toma-alta", r, a + (i + 0.5) * (b - a) / n, "tomas-lugares")
            elif tipo == "pasillo":
                x0, y0, x1, y1 = Polygon(r.poligono).bounds
                if max(x1 - x0, y1 - y0) >= lugares["pasillo_desde_m"]:
                    self.en_pared("toma", r, self.mayor_tramo(r), "tomas-lugares")

    def _cocina(self, r: Recinto) -> None:
        """La encimera se supone en los lados donde están la cocina y el fregadero."""
        w, reg = self.paredes[r.id], self.r.por_id["tomas-encimera"].parametros
        fijos = [q for t in ("cocina", "fregadero") if (q := self.mueble(r, t))]
        lugares = [w.lugar(q) for q in fijos] or [self.mayor_tramo(r)]
        fondos = [next(x for x in reversed(w.lados) if x[0] <= s % w.largo) for s in lugares]
        # Una orilla del mostrador puede partir la misma pared en dos.
        lados = {x[:2] for f in fondos for x in w.lados if x is f or x[1] >= reg["tramo_min_m"] and _sigue(f, x)}
        antes = len(self.salida)
        estorbos = [(s - 0.4, s + 0.4) for t in ("cocina", "refrigeradora") if (q := self.mueble(r, t)) for s in [w.lugar(q)]]
        for a, b in sorted((s, s + largo) for s, largo in lados):
            fuera = [(-1, a), (b, w.largo + 1)]
            for t in w.tramos(ventanas=True, tambien=estorbos + fuera):
                if a - 0.01 <= t[0] and t[1] <= b + 0.01 and t[1] - t[0] >= reg["tramo_min_m"]:
                    for s in w.repartir(t, reg["cada_m"] / 2):
                        punto, giro = w.punto(s)
                        self.poner("toma-alta", r.nivel_id, punto, giro, r, "tomas-encimera")
        # Una encimera muy corta igual lleva dos tomacorrientes, uno por circuito y nunca encima de la cocina.
        cocina = self.mueble(r, "cocina")
        lejos = [s for s, largo, *_ in w.lados if largo >= reg["tramo_min_m"] for s in (s + 0.15 + 0.1 * i for i in range(int((largo - 0.2) / 0.1)))
                 if w.libre(s) and (cocina is None or math.dist(w.punto(s)[0], cocina) >= 0.5)]
        while len(self.salida) - antes < 2 and (libres := [s for s in lejos if self._desocupado(r.nivel_id, w.punto(s)[0])]):
            puestos = [d.posicion for d in self.salida[antes:]]

            def nota(s: float) -> tuple:
                q = w.punto(s)[0]
                return (not any(a <= s <= a + largo for a, largo in lados), -min([0.6, *(math.dist(q, x) for x in puestos)]), math.dist(q, w.punto(lugares[0])[0]), s)
            punto, giro = w.punto(min(libres, key=nota))
            self.poner("toma-alta", r.nivel_id, punto, giro, r, "tomas-encimera")
        if q := self.mueble(r, "refrigeradora"):
            self.en_pared("toma", r, w.lugar(q), "refrigeradora")
        if self.unidad and not self.recintos("cuarto-pilas"):  # un apartamento no tiene patio: la lavadora va donde hay agua
            self.en_pared("toma-alta", r, self.mayor_tramo(r), "lavanderia")
        self._seguidas(r, w.tramos(tambien=[(s, s + largo) for s, largo in lados]))

    # --- Exterior ---

    def puertas_afuera(self, nivel: str) -> list[tuple[Abertura, Recinto, Recinto | None]]:
        """Puertas y pasos de un cuarto a la intemperie, primero la entrada principal."""
        lista = []
        for a in self.p.aberturas:
            if a.nivel_id != nivel or a.tipo == "ventana" or a.id in self.ajenas:
                continue
            dentro = [r for r in self.lados[a.id] if not r.exterior.valor]
            if len(dentro) == 1:
                lista.append((a, dentro[0], next((r for r in self.lados[a.id] if r.exterior.valor), None)))
        return sorted(lista, key=lambda x: (x[1].tipo.valor not in SOCIALES, -math.dist(*x[0].extremos), x[0].id))

    def exterior(self) -> None:
        for i, n in enumerate(self.p.niveles):
            f, puertas = self.fachadas[n.id], self.puertas_afuera(n.id)
            if f is None:
                continue
            giros = []  # hacia dónde mira cada tomacorriente exterior
            for k, (a, _, fuera) in enumerate(puertas):
                h = next((h for h in f.huecos if h.abertura.id == a.id), None)
                if h is None or (fuera is None and k):
                    continue
                self.en_pared("luz-pared", fuera, h.hasta + JUNTO, "iluminacion-minima", pared=f, nivel=n.id)
                giros.append(self.en_pared("toma-exterior", fuera, h.desde - 0.4, "tomas-lugares", pared=f, nivel=n.id).rotacion_grados)
            if i == 0 and giros and not self.unidad and not any(math.cos(math.radians(g - giros[0])) < -0.7 for g in giros[1:]):
                atras = [(largo, s + largo / 2) for s, largo, _, u in f.lados
                         if math.cos(math.atan2(u[1], u[0]) - math.radians(giros[0])) < -0.7]
                if atras:
                    self.en_pared("toma-exterior", None, max(atras)[1], "tomas-lugares", pared=f, nivel=n.id)
                    if not self.recintos("cuarto-pilas"):  # lo habitual es que la pila esté en el patio de atrás
                        self.en_pared("toma-exterior", None, max(atras)[1] + 1, "lavanderia", pared=f, nivel=n.id)

    def alero(self) -> None:
        """Un proyector doble en el alero de atrás, junto al tomacorriente de ese lado."""
        afuera = [d for d in self.salida if d.tipo == "toma-exterior"]
        if self.unidad or not afuera:
            return
        frente = math.radians(afuera[0].rotacion_grados)
        if atras := next((d for d in afuera[1:] if math.cos(math.radians(d.rotacion_grados) - frente) < -0.7), None):
            f = self.fachadas[atras.nivel_id]
            self.en_pared("proyector", None, f.lugar(atras.posicion) + 0.6, "alero", pared=f, nivel=atras.nivel_id)

    # --- Luces y apagadores ---

    def luces(self) -> None:
        sin = self.r.valor("iluminacion-minima", "sin_luz")
        for r in self.p.recintos:
            con_luz = any(d.recinto_id == r.id and clase(d.tipo) == "luz" for d in self.salida)
            if r.tipo.valor in sin or (r.exterior.valor and con_luz):
                continue
            forma = Polygon(r.poligono)
            x0, y0, x1, y1 = forma.bounds
            afuera = r.exterior.valor or r.tipo.valor == "cochera"
            cada = separacion_luces(self.criterios, r.tipo.valor, afuera)
            nx, ny = (max(1, round(x / cada)) for x in (x1 - x0, y1 - y0))
            puntos = [q for j in range(ny) for i in range(nx)
                      if forma.buffer(-0.3).contains(q := Point(x0 + (x1 - x0) * (i + 0.5) / nx, y0 + (y1 - y0) * (j + 0.5) / ny))]
            mesa = self.mueble(r, "comedor", "mesa") if r.tipo.valor in ("comedor", "desayunador", "sala-comedor", "cocina") else None
            puntos = puntos or [Point(shapely.maximum_inscribed_circle(forma, 0.05).coords[0])]
            for q in [*puntos, *self._vestibulos(r, forma, puntos)]:
                if mesa and math.dist(mesa, (q.x, q.y)) < 0.9:
                    continue  # ahí va la colgante
                self.poner("spot" if r.tipo.valor in ("sala", "sala-tv") else "luz", r.nivel_id, (round(q.x, 3), round(q.y, 3)), 0, r, "iluminacion-minima")
            if mesa:
                self.poner("colgante", r.nivel_id, (round(mesa[0], 3), round(mesa[1], 3)), 0, r, "iluminacion-minima")
            if r.tipo.valor == "bano":  # siempre una sobre el lavatorio
                self.en_pared("luz-pared", r, self.lavatorio(r), "iluminacion-minima")
                cerca = lambda q: any(math.dist(q, d.posicion) < 0.5 for d in self.salida if d.recinto_id == r.id and not catalogo().tipos[d.tipo].muro)  # noqa: E731
                if (q := self.mueble(r, "ducha")) and forma.buffer(-0.2).contains(Point(q)) and not cerca(q):
                    self.poner("spot-pequeno", r.nivel_id, (round(q[0], 3), round(q[1], 3)), 0, r, "ducha")
                if not self._ventila(r):  # el aire sale por un extractor
                    self._extractor(r, forma)

    def _vestibulos(self, r: Recinto, forma: Polygon, luces: list[Point]) -> list[Point]:
        """El rincón angosto por donde se entra a otros cuartos lleva su propia luz: la del centro no le llega."""
        anchos = shapely.get_parts(forma.buffer(-ANGOSTO_M / 2))
        if r.exterior.valor or not len(anchos):
            return []
        puertas = [LineString(h.abertura.extremos).centroid for h in self.paredes[r.id].huecos if h.abertura.tipo == "puerta"]
        sobra = shapely.get_parts(forma.difference(max(anchos, key=lambda g: g.area).buffer(ANGOSTO_M / 2 + 0.05)))
        return [Point(shapely.maximum_inscribed_circle(z, 0.05).coords[0]) for z in sobra
                if z.area >= VESTIBULO_M2 and sum(z.distance(q) < 0.2 for q in puertas) >= 2 and not any(z.buffer(0.3).contains(q) for q in luces)]

    def _ventila(self, r: Recinto) -> bool:
        """Con ventana, o con una pared a la calle donde el plano puede traer una que no se reconoció."""
        w, f = self.paredes[r.id], None if self.unidad else self.fachadas[r.nivel_id]
        afuera = f and sum(f.anillo.distance(Point(w.punto(w.largo * k / 40)[0])) < 0.35 for k in range(40)) * w.largo / 40
        return bool(afuera and afuera > 0.8) or any(h.abertura.tipo == "ventana" for h in w.huecos)

    def _extractor(self, r: Recinto, forma: Polygon) -> None:
        x0, y0, x1, y1 = forma.bounds
        meta = self.mueble(r, "inodoro", "ducha") or forma.centroid.coords[0]
        rejilla = [Point(x0 + (x1 - x0) * i / 10, y0 + (y1 - y0) * j / 10) for i in range(11) for j in range(11)]
        libres = [q for q in rejilla if forma.buffer(-0.25).contains(q) and all(math.dist(q.coords[0], o) >= 0.4 for o in self.ocupados[r.nivel_id])]
        if libres:
            q = min(libres, key=lambda q: (q.distance(Point(meta)), q.x, q.y))
            self.poner("extractor", r.nivel_id, (round(q.x, 3), round(q.y, 3)), 0, r, "extractor")

    def entrada(self, r: Recinto) -> list[Abertura]:
        """Las puertas de un cuarto, primero por donde se entra."""
        def orden(a: Abertura):
            otro = self.otro_lado(a, r)
            tipo = otro.tipo.valor if otro and not otro.exterior.valor else None
            if tipo is None:  # da afuera
                return (0 if r.tipo.valor in SOCIALES else 50), -math.dist(*a.extremos), a.id
            return 1 + (ENTRADAS.index(tipo) if tipo in ENTRADAS else 40), a.tipo == "vano", a.id
        return sorted((h.abertura for h in self.paredes[r.id].huecos if h.abertura.tipo != "ventana"), key=orden)

    def junto_a(self, r: Recinto, a: Abertura) -> float:
        """Al lado de la puerta donde está la cerradura, si se conoce la bisagra."""
        w = self.paredes[r.id]
        h = next(h for h in w.huecos if h.abertura.id == a.id)
        lados = [h.hasta + JUNTO, h.desde - JUNTO]
        if a.bisagra and abs(w.lugar(a.bisagra) - h.hasta) < abs(w.lugar(a.bisagra) - h.desde):
            lados.reverse()
        return next((s for s in lados if w.libre(s)), lados[0])

    def apagadores(self) -> None:
        por_recinto = defaultdict(list)
        sueltas = []
        for d in self.salida:
            if clase(d.tipo) == "luz" and d.tipo != EMERGENCIA:
                (por_recinto[d.recinto_id] if d.recinto_id else sueltas).append(d.id)
        for r in self.p.recintos:
            luces, puertas = por_recinto.get(r.id), self.entrada(r)
            if not luces:
                continue
            if r.exterior.valor or r.tipo.valor == "cochera":  # se enciende desde adentro
                forma = Polygon(r.poligono)
                adentro = [(a, o) for a in puertas if (o := self.otro_lado(a, r)) and not o.exterior.valor] or sorted(
                    ((a, o) for a, o, _ in self.puertas_afuera(r.nivel_id) if o.id != r.id and forma.distance(Point(a.extremos[0])) < 3),
                    key=lambda x: forma.distance(Point(x[0].extremos[0])))
                if adentro:
                    a, o = adentro[0]
                    self.en_pared("apagador", o, self.junto_a(o, a), "iluminacion-minima", controla=luces)
                    continue
            if not puertas:
                self.en_pared("apagador", r, self.mayor_tramo(r), "iluminacion-minima", controla=luces)
                continue
            lugares = [self.junto_a(r, puertas[0])]
            if r.tipo.valor in ("pasillo", "gradas", "sala", "sala-comedor", "sala-tv") and len(puertas) > 1:
                w = self.paredes[r.id]
                otro = max((self.junto_a(r, a) for a in puertas[1:]), key=lambda s: math.dist(w.punto(s)[0], w.punto(lugares[0])[0]))
                if math.dist(w.punto(otro)[0], w.punto(lugares[0])[0]) >= 3:
                    lugares.append(otro)
            for s in lugares:
                self.en_pared("apagador-3v" if len(lugares) > 1 else "apagador", r, s, "iluminacion-minima", controla=luces)
        for n in self.p.niveles:
            suyas = [i for i in sueltas if any(d.id == i and d.nivel_id == n.id for d in self.salida)]
            if suyas and (puertas := self.puertas_afuera(n.id)):
                a, r, _ = puertas[0]
                self.en_pared("apagador", r, self.junto_a(r, a), "iluminacion-minima", controla=suyas)
        self._juntar()

    def _juntar(self) -> None:
        """Los apagadores que quedan uno al lado del otro son uno doble o triple, cada tecla con sus luces."""
        luces, quedan = {d.id: d for d in self.salida if clase(d.tipo) == "luz"}, []
        for d in self.salida:
            if clase(d.tipo) == "apagador":
                i = next((i for i, o in enumerate(quedan) if clase(o.tipo) == "apagador" and o.recinto_id == d.recinto_id and math.dist(o.posicion, d.posicion) <= JUNTOS
                          and abs(o.rotacion_grados - d.rotacion_grados) < 1 and len({grupo_de(luces[k]) for k in (*o.controla, *d.controla)}) <= 3), None)
                if i is not None:
                    o = quedan[i]
                    quedan[i] = o.model_copy(update={"controla": [*o.controla, *(k for k in d.controla if k not in o.controla)],
                                                     "tipo": "apagador-3v" if "apagador-3v" in (o.tipo, d.tipo) else "apagador"})
                    continue
            quedan.append(d)
        self.salida = quedan

    # --- Áreas comunes de un edificio ---

    def emergencia(self) -> None:
        """Por donde se sale tiene que haber luz aunque se vaya la corriente."""
        cada = self.r.valor("criterio-edificio", "emergencia_cada_m")
        for r in self.recintos("pasillo", "gradas", "cochera", "corredor"):
            x0, y0, x1, y1 = Polygon(r.poligono).bounds
            tramos = sorted(self.paredes[r.id].tramos(ventanas=True), key=lambda t: t[0] - t[1])[:max(1, math.ceil(max(x1 - x0, y1 - y0) / cada))]
            for a, b in tramos:
                self.en_pared(EMERGENCIA, r, (a + b) / 2, "emergencia")

    def toma_de_afuera(self) -> None:
        if not any(d.tipo == "toma-exterior" for d in self.salida):
            for r in sorted((r for r in self.p.recintos if r.exterior.valor), key=lambda r: -Polygon(r.poligono).area)[:1]:
                self.en_pared("toma-exterior", r, self.mayor_tramo(r), "tomas-lugares")

    # --- Equipos, telecomunicaciones y tablero ---

    def equipo(self, c: Circuito) -> Dispositivo | None:
        """La salida de un circuito que alimenta un equipo."""
        e = next((e for e in self.p.requisitos.equipos if e.id == c.equipo_id), None)
        tipo = e.tipo if e else c.equipo_id.removeprefix(PREVISTA) if c.uso == "prevista" else c.uso
        if tipo.startswith("aire"):
            return self._aire(c, next((r for r in self.p.recintos if e and r.id == e.recinto_id), None), None if e else int(tipo.split("-")[1]) - 1)
        tipos, mueble = LUGARES.get(tipo, ((), None))
        propio = next((r for r in self.p.recintos if e and r.id == e.recinto_id), None)
        opciones = [propio] if propio else self.recintos(*tipos) or [r for r in self.p.recintos if "cocina" in tipos and r.id in self.cocinas]
        if tipo == "secadora" and not opciones:
            opciones = [r for r in self.p.recintos if self.mueble(r, "secadora", "lavadora")]
        if self.unidad == unidades.COMUN:
            opciones = opciones or self.p.recintos[:1]
        if not opciones:
            return None
        r = next((r for r in opciones if mueble and self.mueble(r, mueble)), opciones[0])
        toma = ("toma-240" if c.volts == 240 else "toma-alta" if tipo == "microondas" else "toma") if tipo in CON_ENCHUFE else "salida-equipo"
        if tipo == "refrigeradora":  # ya tiene su tomacorriente: solo cambia de circuito
            for i, d in enumerate(self.salida):
                if d.recinto_id == r.id and d.procedencia.metodo == "refrigeradora":
                    self.salida[i] = d.model_copy(update={"circuito_id": c.id})
                    return self.salida[i]
        q = self.mueble(r, mueble) or (self.mueble(r, "lavadora", "pila") if tipo == "secadora" else self.mueble(r, "cocina") if tipo == "horno" else None)
        w = self.paredes[r.id]
        s = w.lugar(q) if q else w.lugar(f) + 0.9 if tipo == "cocina" and (f := self.mueble(r, "fregadero")) else self.mayor_tramo(r)
        return self.en_pared(toma, r, s, "equipo", c.id, altura=self.r.valor("criterio-previstas", "cargador")["altura_m"] if tipo == "cargador" else None)

    def _aire(self, c: Circuito, r: Recinto | None, i: int | None) -> Dispositivo | None:
        """La evaporadora en una pared del dormitorio que dé afuera, y la condensadora del otro lado."""
        cuartos = dormitorios(self.p)
        if i is None:  # un equipo sin cuarto va al primero que no tenga
            con = {d.recinto_id for d in (*self.p.dispositivos, *self.salida) if d.tipo == "evaporadora"}
            cuartos, i = [x for x in cuartos if x.id not in con], 0
        r = r or (cuartos[i] if i < len(cuartos) else None)
        if r is None:
            return None
        w, f = self.paredes[r.id], None if self.unidad else self.fachadas[r.nivel_id]
        s = self.mayor_tramo(r)
        if f:
            lugares = [a + (b - a) * k / 8 for a, b in w.tramos(ventanas=True) if b - a >= 0.9 for k in range(1, 8)]
            cama = self.mueble(r, "cama")
            s = min(lugares, key=lambda x: (f.anillo.distance(Point(w.punto(x)[0])) > 0.5, math.dist(w.punto(x)[0], cama) if cama else 0, x), default=s)
        d = self.en_pared("evaporadora", r, s, "equipo", c.id)
        if f:
            self.en_pared("condensadora", None, f.lugar(d.posicion), "equipo", c.id, pared=f, nivel=r.nivel_id)
        return d

    def campana(self) -> None:
        """El tomacorriente del extractor de la cocina, arriba de ella."""
        if any(e.tipo == "extractor" for e in self.p.requisitos.equipos):
            return
        for r in (r for r in self.p.recintos if r.id in self.cocinas):
            if q := self.mueble(r, "cocina"):
                self.en_pared("toma-extractor", r, self.paredes[r.id].lugar(q), "campana")

    def detectores(self) -> None:
        """Uno en cada dormitorio y otro afuera, cerca de ellos. Lejos de la cocina y de la puerta del baño."""
        reg, cuartos = self.r.por_id["detectores-humo"].parametros, self.recintos("dormitorio")
        for n in self.p.niveles:
            suyos = [r for r in cuartos if r.nivel_id == n.id]
            afuera = [r for r in self.recintos("pasillo", "sala", "sala-comedor", "sala-tv", "comedor", "oficina") if r.nivel_id == n.id]
            centro = shapely.union_all([Polygon(r.poligono) for r in suyos]).centroid if suyos else None
            if afuera and centro:
                afuera.sort(key=lambda r: (round(Polygon(r.poligono).distance(centro)), r.tipo.valor != "pasillo", r.id))
            cocinas = [Point(m.posicion) for r in self.recintos("cocina", "sala-comedor") if r.nivel_id == n.id for m in self.p.muebles
                       if m.recinto_id == r.id and m.tipo == "cocina"]
            banos = [Point(q) for r in self.recintos("bano") if r.nivel_id == n.id for h in self.paredes[r.id].huecos if h.abertura.tipo == "puerta"
                     for q in h.abertura.extremos]
            for r in suyos + afuera[:1]:
                forma = Polygon(r.poligono)
                x0, y0, x1, y1 = forma.buffer(-0.5).bounds or forma.bounds
                meta = forma.centroid if r in suyos or centro is None else centro

                def nota(q: Point) -> tuple:
                    mal = any(q.distance(k) < reg["cocina_a_m"] for k in cocinas) + any(q.distance(b) < reg["puerta_bano_a_m"] for b in banos)
                    return mal, q.distance(meta), q.x, q.y
                rejilla = [Point(x0 + (x1 - x0) * i / 12, y0 + (y1 - y0) * j / 12) for i in range(13) for j in range(13)]
                libres = [q for q in rejilla if forma.buffer(-0.3).contains(q) and all(math.dist(q.coords[0], o) >= 0.5 for o in self.ocupados[n.id])]
                if libres:
                    q = min(libres, key=nota)
                    self.poner("detector-humo", n.id, (round(q.x, 3), round(q.y, 3)), 0, r, "detectores-humo")

    def telecom(self) -> None:
        for r in self.recintos("sala", "sala-comedor", "sala-tv", "dormitorio", "oficina"):
            tele = self.mueble(r, "television")
            q = tele or self.mueble(r, "escritorio")
            s = self.paredes[r.id].lugar(q) if q else self.enfrente(r)
            s = self.mayor_tramo(r) if s is None else s
            if r.tipo.valor == "oficina" and not tele:
                self.en_pared("telecom", r, s, "telecomunicaciones")
                continue
            # Detrás del televisor: su tomacorriente y la salida de señal, a la misma altura.
            toma = self.en_pared("toma-tv", r, s, "televisor")
            self.en_pared("telecom", r, self.paredes[r.id].lugar(toma.posicion) + APARTE + 0.03, "telecomunicaciones", altura=toma.altura_m.valor)

    def poner_tableros(self) -> None:
        """El principal en la planta más baja, y otro en cada planta alta grande."""
        primero, *otras = [n.id for n in self.p.niveles]
        self._tablero(primero, self.criterios.tablero)
        if primero in self.tableros and not self.criterios.un_tablero:
            areas = area_por_planta(self.p)
            for n in otras:
                if areas.get(n, 0) >= self.r.valor("criterio-tableros", "planta_desde_m2"):
                    self._tablero(n, None)

    def _tablero(self, nivel: str, preferido: str | None) -> None:
        reg = self.r.por_id["ubicacion-tablero"].parametros
        opciones = {*PARA_TABLERO, *([preferido] if preferido else [])} - set(reg["prohibidos"])
        # Los de arriba, cerca del principal: el cable entre los dos sale más corto.
        principal = next(iter(self.tableros.values()), None)
        mejor = None
        for r in self.p.recintos:
            if r.nivel_id != nivel or r.tipo.valor not in opciones or r.exterior.valor:
                continue
            w = self.paredes[r.id]
            for a, b in w.tramos(ventanas=True):
                for desde, largo, *_ in w.lados:
                    for vuelta in (0, w.largo):
                        x0, x1 = max(a, desde + vuelta), min(b, desde + largo + vuelta)
                        if x1 - x0 < reg["ancho_m"]:
                            continue
                        for i in range(1, 8):
                            s = x0 + reg["ancho_m"] / 2 + (x1 - x0 - reg["ancho_m"]) * (i - 1) / 6
                            punto, giro = w.punto(s)
                            if not self._desocupado(nivel, punto):
                                continue
                            g = math.radians(giro)
                            u, v = (math.cos(g), math.sin(g)), (-math.sin(g), math.cos(g))
                            m, d = reg["ancho_m"] / 2, reg["fondo_m"]
                            frente = Polygon([(punto[0] + u[0] * x + v[0] * y, punto[1] + u[1] * x + v[1] * y) for x, y in ((-m, 0), (m, 0), (m, d), (-m, d))])
                            cabe = Polygon(r.poligono).buffer(0.02).contains(frente)
                            estorba = any(k.recinto_id == r.id and frente.buffer(0.3).contains(Point(k.posicion)) for k in self.p.muebles)
                            nota = not cabe, estorba, r.tipo.valor != preferido, PARA_TABLERO.index(r.tipo.valor) if r.tipo.valor in PARA_TABLERO else -1, *((round(math.dist(punto, principal[0]), 2),) if principal else ()), r.id, i
                            if mejor is None or nota < mejor[0]:
                                mejor = nota, r, punto, giro, s
        if mejor is None and self.unidad == unidades.COMUN and (suyos := [r for r in self.p.recintos if r.nivel_id == nivel]):
            r = max(suyos, key=lambda r: (r.tipo.valor in ("corredor", "cochera", "pasillo"), Polygon(r.poligono).area))
            punto, giro = self.paredes[r.id].punto(s := self.mayor_tramo(r))
            mejor = None, r, punto, giro, s
        if mejor:
            _, r, punto, giro, s = mejor
            self.tableros[nivel] = punto, giro
            self.ocupados[nivel] += [punto, *(self.paredes[r.id].punto(s + k)[0] for k in (-0.2, 0.2))]
            if principal is None and self.unidad != unidades.COMUN:
                self.en_pared("caja-telecom", r, s + 0.55, "telecomunicaciones")


def _en_orden(recintos: list[Recinto], niveles: list[str], inicio: Punto) -> list[Recinto]:
    """Cada recinto sigue al más cercano, para que un circuito cubra una zona continua."""
    lista = []
    for n in niveles:
        quedan, q = [r for r in recintos if r.nivel_id == n], inicio
        while quedan:
            r = min(quedan, key=lambda r: (Polygon(r.poligono).centroid.distance(Point(q)), r.id))
            quedan.remove(r)
            lista.append(r)
            q = Polygon(r.poligono).centroid.coords[0]
    return lista


def _por_planta(ids: list[str], salidas: dict[str, int]) -> list[tuple[list[str], list[str]]]:
    """Reparte circuitos entre las plantas según sus salidas, por lo menos uno a cada una. Si no alcanzan, son de todas."""
    if len(ids) < len(salidas):
        return [(list(salidas), ids)]
    cuantos = dict.fromkeys(salidas, 1)
    for _ in range(len(ids) - len(salidas) if salidas else 0):
        cuantos[max(cuantos, key=lambda n: salidas[n] / cuantos[n])] += 1
    quedan = iter(ids)
    return [([n], [next(quedan) for _ in range(k)]) for n, k in cuantos.items()]


def _circuitos(pr: Proponente, circuitos: list[Circuito]) -> None:
    """Asigna cada salida a un circuito. Los de cocina, baño, lavandería y equipos son exclusivos."""
    por_uso = defaultdict(list)
    for c in circuitos:
        por_uso[c.uso].append(c.id)
    tipos = {r.id: r.tipo.valor for r in pr.p.recintos}
    de_cocina, k = pr.r.valor("tomas-encimera", "recintos_circuito"), 0
    asignado: dict[str, str] = {}
    comunes = {uso: defaultdict(list) for uso in ("general", "iluminacion", "humo", "bano")}
    for d in pr.salida:
        if d.circuito_id or clase(d.tipo) not in ("toma", "luz", "detector"):
            continue
        if clase(d.tipo) != "toma":
            comunes["humo" if clase(d.tipo) == "detector" else "iluminacion"][d.recinto_id or d.nivel_id].append(d.id)
            continue
        tipo = tipos.get(d.recinto_id)
        if d.procedencia.metodo == "lavanderia" and por_uso["lavanderia"]:
            asignado[d.id] = por_uso["lavanderia"][0]
        elif d.tipo == "toma-exterior" and por_uso["exteriores"]:
            asignado[d.id] = por_uso["exteriores"][0]
        elif (tipo in de_cocina or d.recinto_id in pr.cocinas and d.procedencia.metodo in ("tomas-encimera", "refrigeradora", "campana")) and por_uso["tomas-cocina"]:
            asignado[d.id] = por_uso["tomas-cocina"][k % len(por_uso["tomas-cocina"])]
            k += 1
        elif tipo == "bano" and por_uso["bano"]:
            comunes["bano"][d.recinto_id].append(d.id)
        elif tipo == "cuarto-pilas" and por_uso["lavanderia"]:
            asignado[d.id] = por_uso["lavanderia"][0]
        else:
            comunes["general"][d.recinto_id or d.nivel_id].append(d.id)
    # Lo de afuera va con su planta. Cada planta tiene sus circuitos, si alcanzan.
    inicio = next(iter(pr.tableros.values()), ((0.0, 0.0), 0))
    orden = {n.id: [n.id, *(r.id for r in _en_orden(pr.p.recintos, [n.id], pr.tableros.get(n.id, inicio)[0]))] for n in pr.p.niveles}
    for uso, por_recinto in comunes.items():
        if not (ids := por_uso[uso]):
            continue
        cuenta = {n: k for n, l in orden.items() if (k := sum(len(por_recinto.get(r, [])) for r in l))}
        for plantas, suyas in _por_planta(ids, cuenta):
            if plantas:
                asignado.update(_seguidos(por_recinto, [r for n in plantas for r in orden[n]], suyas))
    pr.salida = [d.model_copy(update={"circuito_id": asignado[d.id]}) if d.id in asignado else d for d in pr.salida]
    de = {d.id: d.circuito_id for d in pr.salida}
    pr.salida = [d.model_copy(update={"circuito_id": de[d.controla[0]]}) if d.controla else d for d in pr.salida]


def proponer(campos: dict, criterios: Criterios | None = None) -> dict:
    """Los campos del proyecto con una propuesta nueva. Reemplaza la instalación que hubiera."""
    campos = {**campos, "dispositivos": [], "tableros": [], "circuitos": []}
    if not es_edificio(p := SimpleNamespace(**campos)):
        s = _proponer(campos, criterios)
        return asentar({**campos, "dispositivos": s.dispositivos, "tableros": s.tableros, "circuitos": s.circuitos})
    # Los apartamentos iguales llevan la misma instalación: se piensa una vez.
    hechos: dict[str, SimpleNamespace] = {}
    for u in unidades.apartamentos(p.recintos):
        modelo = next(((s, c) for v, s in hechos.items() if (c := copia(p, v, u))), None)
        hechos[u] = calcar(p, modelo[0], u, modelo[1]) if modelo else _proponer(vars(recortar(p, u, True)), criterios)
    comun = recortar(p, unidades.COMUN, True)
    if comun.recintos or comun.requisitos.equipos:
        hechos[unidades.COMUN] = _proponer(vars(comun), None)
    for s in hechos.values():
        for lista, suyos in zip((p.tableros, p.circuitos, p.dispositivos), devolver(s), strict=True):
            lista += suyos
    return asentar(vars(p))


def copiar_a_iguales(campos: dict, u: str) -> tuple[dict, list[str]]:
    """Pone la instalación de un apartamento en los que son iguales. Devuelve en cuáles."""
    p = SimpleNamespace(**campos)
    s, puestos = recortar(p, u), []
    ajenos = {d.id for v in unidades.apartamentos(p.recintos) for d in recortar(p, v).dispositivos if v != u}
    usados = {d.id for d in p.dispositivos} - ajenos
    for v in unidades.apartamentos(p.recintos):
        if v == u or not (c := copia(p, u, v)):
            continue
        otra = calcar(p, s, v, c)
        tableros, circuitos, dispositivos = devolver(otra)
        viejos = {d.id for d in recortar(p, v).dispositivos}
        if usados & {d.id for d in dispositivos}:  # un id de la propuesta que la persona pasó a otro apartamento
            nuevos = {d.id: f"{d.id}-{v}" for d in dispositivos}
            dispositivos = [d.model_copy(update={"id": nuevos[d.id], "controla": [nuevos[i] for i in d.controla]}) for d in dispositivos]
        p.dispositivos = [d for d in p.dispositivos if d.id not in viejos] + dispositivos
        p.tableros = [t for t in p.tableros if unidades.de_tablero(t.id) != v] + tableros
        p.circuitos = [x for x in p.circuitos if unidades.de_circuito(x.id) != v] + circuitos
        puestos.append(v)
    return asentar(vars(p)), puestos


def _proponer(campos: dict, criterios: Criterios | None) -> SimpleNamespace:
    """La instalación de una vivienda o de las áreas comunes, sin calcular."""
    campos, comun = {**campos}, campos.get("unidad") == unidades.COMUN
    pr = Proponente(SimpleNamespace(**campos), criterios=criterios)
    tableros, circuitos, _ = circuitos_de(campos)
    pr.tomas()
    pr.poner_tableros()
    pr.exterior()
    pr.luces()
    pr.alero()
    if comun:  # sus circuitos salen de lo que se ubicó
        pr.emergencia()
        pr.toma_de_afuera()
        campos["dispositivos"] = pr.salida
        tableros, circuitos, _ = circuitos_de(campos)
    if por_circuito := pr.criterios.luces_por_circuito:  # antes de los equipos, que ya usan el número de su circuito
        luces = Counter(d.nivel_id for d in pr.salida if clase(d.tipo) == "luz")
        tableros, circuitos, _ = circuitos_de(campos, sum(max(1, int(n / por_circuito + 0.5)) for n in luces.values()))
    if any(c.uso == "humo" for c in circuitos):
        pr.detectores()
    pr.apagadores()
    equipos = [c for c in circuitos if c.uso not in SIN_EQUIPO]
    for c in (c for c in equipos if c.uso != "prevista"):
        pr.equipo(c)
    if not comun:
        pr.campana()
    for c in (c for c in equipos if c.uso == "prevista"):
        pr.equipo(c)
    if not comun:
        pr.telecom()
    aplicar(pr, pr.criterios)
    _circuitos(pr, circuitos)
    usados = {d.circuito_id for d in pr.salida}
    # Una encimera corta no llena los circuitos de cocina de la oficina; los dos del reglamento quedan siempre.
    de_mas = [c.id for c in circuitos if c.uso == "tomas-cocina"][pr.r.por_id["circuitos-minimos"].parametros["cantidad"]["tomas-cocina"]:]
    circuitos = [c for c in circuitos if c.id in usados or not (_es_opcional(c) or c.id in de_mas)]
    if pr.tableros and tableros:
        (nivel, (punto, giro)), *otros = pr.tableros.items()
        tableros = [tableros[0].model_copy(update={"nivel_id": nivel, "posicion": punto, "rotacion_grados": giro}),
                    *(otro_tablero(f"T{i}", n, *lugar, tableros[0].id) for i, (n, lugar) in enumerate(otros, 2))]
    return SimpleNamespace(**{**campos, "dispositivos": pr.salida, "tableros": tableros, "circuitos": circuitos})


class NoAlcanza(ValueError):
    pass


def repartir_luces(campos: dict, nivel: str, cuantos: int, unidad: str | None = None) -> dict:
    """Las luces de una planta en `cuantos` circuitos, por cuartos vecinos. Lo demás no cambia. En un edificio, las de una unidad."""
    p = SimpleNamespace(**campos)
    if es_edificio(p):
        if not any(unidades.de_tablero(t.id) == unidad for t in p.tableros) or not unidad:
            raise NoAlcanza("Elija el apartamento")
        s = recortar(p, unidad)
        r = _repartir_luces(vars(s), nivel, cuantos)
        for k, suyos in zip(("tableros", "circuitos"), devolver(SimpleNamespace(**r)), strict=False):
            campos = {**campos, k: [x for x in getattr(p, k) if (unidades.de_tablero if k == "tableros" else unidades.de_circuito)(x.id) != unidad] + suyos}
        nuevos = {d.id: d for d in devolver(SimpleNamespace(**r))[2]}
        r = asentar({**campos, "dispositivos": [nuevos.get(d.id, d) for d in p.dispositivos]})
        cuenta, pedidos = (sum(c.uso == "iluminacion" and unidades.de_circuito(c.id) == unidad for c in x) for x in (r["circuitos"], campos["circuitos"]))
    else:
        parcial = _repartir_luces(campos, nivel, cuantos)
        r = asentar(parcial)
        cuenta, pedidos = (sum(c.uso == "iluminacion" for c in x["circuitos"]) for x in (r, parcial))
    if cuenta > pedidos:
        raise NoAlcanza(f"Por el área, hacen falta por lo menos {cuenta} circuitos de luces en total")
    return r


def _repartir_luces(campos: dict, nivel: str, cuantos: int) -> dict:
    p = SimpleNamespace(**campos)
    luces = defaultdict(list)
    for d in p.dispositivos:
        if clase(d.tipo) == "luz" and d.nivel_id == nivel:
            luces[d.recinto_id or nivel].append(d.id)
    total = sum(map(len, luces.values()))
    if not 1 <= cuantos <= total:
        raise NoAlcanza("Cada circuito necesita por lo menos una luz")
    de_luz = [c for c in p.circuitos if c.uso == "iluminacion"]
    ajenos = {d.circuito_id for d in p.dispositivos if clase(d.tipo) == "luz" and d.nivel_id != nivel}
    propios = [c.id for c in de_luz if c.id not in ajenos][:cuantos]
    usados = {c.id for c in p.circuitos}
    nuevos = [i for k in range(1, len(usados) + cuantos + 1) if (i := f"C{k}") not in usados][:cuantos - len(propios)]
    quedan = [c for c in p.circuitos if c.uso != "iluminacion" or c.id in ajenos or c.id in propios]
    circuitos = [*quedan, *(de_luz[0].model_copy(update={"id": i}) for i in nuevos)]
    tablero = next((t.posicion for t in p.tableros if t.nivel_id == nivel and t.posicion), p.tableros[0].posicion or (0.0, 0.0))
    orden = [nivel, *(r.id for r in _en_orden(p.recintos, [nivel], tablero))]
    asignado = _seguidos(luces, orden, propios + nuevos)
    return {**campos, "circuitos": circuitos,
            "dispositivos": [d.model_copy(update={"circuito_id": asignado[d.id]}) if d.id in asignado else d for d in p.dispositivos]}


def _seguidos(por_recinto: dict[str, list[str]], orden: list[str], ids: list[str]) -> dict[str, str]:
    """Reparte las salidas en partes parecidas sin separar un cuarto, salvo que haya más circuitos que cuartos."""
    asignado, total, llevamos = {}, sum(len(por_recinto.get(r, [])) for r in orden), 0
    lugar = lambda x: ids[min(len(ids) - 1, int(x * len(ids) / total))]  # noqa: E731
    for r in orden:
        suyos = por_recinto.get(r, [])
        asignado.update(dict.fromkeys(suyos, lugar(llevamos + len(suyos) / 2)))
        llevamos += len(suyos)
    if len(set(asignado.values())) < len(ids):  # un cuarto grande se tragó un circuito: se cuenta luz por luz
        todas = [i for r in orden for i in por_recinto.get(r, [])]
        asignado = {i: lugar(k + 0.5) for k, i in enumerate(todas)}
    return asignado


def salidas_nuevas(campos: dict, circuitos: list[Circuito]) -> list[Dispositivo]:
    """Las salidas de equipos que se agregaron después de la propuesta."""
    pr = Proponente(SimpleNamespace(**campos), {d.id for d in campos["dispositivos"]})
    for c in circuitos:
        if c.uso not in SIN_EQUIPO:
            pr.equipo(c)
        elif c.uso == "humo":
            pr.detectores()
            pr.salida = [d.model_copy(update={"circuito_id": c.id}) if clase(d.tipo) == "detector" and not d.circuito_id else d for d in pr.salida]
    return pr.salida


def comparar(propuesto: Proyecto, final: Proyecto) -> dict:
    """Qué corrigió la persona. Es la materia prima para que la propuesta mejore."""
    tipos = {r.id: r.tipo.valor for r in final.recintos}
    antes, despues = {d.id: d for d in propuesto.dispositivos}, {d.id: d for d in final.dispositivos}
    cuenta = dict(propuestos=len(antes), sin_cambio=0, movidos=0, cambiados=0, eliminados=0, agregados=0)
    correcciones = []

    def anotar(accion: str, d: Dispositivo, **otros) -> None:
        cuenta[accion] += 1
        correcciones.append({"accion": accion, "id": d.id, "tipo": d.tipo, "recinto": tipos.get(d.recinto_id), "metodo": d.procedencia.metodo, **otros})
    for id_, d in antes.items():
        f = despues.get(id_)
        if f is None:
            anotar("eliminados", d)
        elif (f.tipo, f.circuito_id, f.altura_m.valor, set(f.controla) & antes.keys()) != (
                d.tipo, d.circuito_id, d.altura_m.valor, set(d.controla) & despues.keys()):
            anotar("cambiados", d, ahora=f.tipo, circuito=[d.circuito_id, f.circuito_id], altura=[d.altura_m.valor, f.altura_m.valor])
        elif (m := math.dist(d.posicion, f.posicion)) > 0.05 or d.nivel_id != f.nivel_id:
            anotar("movidos", d, metros=round(m, 2))
        else:
            cuenta["sin_cambio"] += 1
    for id_, d in despues.items():
        if id_ not in antes and d.procedencia.metodo not in ("equipo", "detectores-humo"):
            anotar("agregados", d)
    a, b = ((x.tableros[0].posicion if x.tableros else None) for x in (propuesto, final))
    return {**cuenta, "tablero_movido_m": round(math.dist(a, b), 2) if a and b else None, "correcciones": correcciones}
