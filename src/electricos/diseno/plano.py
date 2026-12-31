"""El plano eléctrico: el DXF original intacto, con la instalación en capas nuevas y los cuadros al lado."""
import math
from pathlib import Path

from ezdxf.document import Drawing
from ezdxf.enums import TextEntityAlignment as TA

from electricos import unidades
from electricos.calc.base import con_supuestos
from electricos.calc.motor import Motor
from electricos.calc.reglas import cargar
from electricos.diseno import cuadros
from electricos.diseno.asentar import TABLERO, espacios, rutas
from electricos.diseno.catalogo import catalogo, clase
from electricos.diseno import croquis, detalles, telecom
from electricos.diseno.cajetin import Cajetin
from electricos.diseno.control import Control, control
from electricos.diseno.edificio import es_edificio, recortar
from electricos.diseno.copia import copiar, piezas_de
from electricos.diseno.laminas import OCULTAS, Zona, agregar_laminas, de_planta, titulo_de
from electricos.diseno.lienzo import (Lienzo, al_archivo, cajas, crear_bloques, crear_capas, crear_estilo, del_archivo, espacio_libre, rotulo_de, textos)
from electricos.diseno.rotulos import RAYAS, ROTULO, SIMBOLO, TEXTO, Ocupado, alrededor, ancho, arco
from electricos.diseno.unifilar import ANCHO as ANCHO_UNIFILAR
from electricos.diseno.unifilar import alto_de, alto_general, dibujar_general, dibujar_tablero
from electricos.extract.control import MARCA
from electricos.ingest.lectura import abrir
from electricos.modelo import Dispositivo, Nivel, Proyecto, Punto
from electricos.ubicacion import Ubicacion

LETRA = 0.1  # m: 2 mm en papel a escala 1:50
FILA = 0.24
ROJO = 1
ALTURA_A_LA_VISTA = ("luz-pared", "toma-tv", "toma-extractor", "evaporadora", "proyector")  # se rotula siempre


def _hacia(d: Dispositivo, metros: float) -> Punto:
    """Un punto hacia dentro del cuarto desde un dispositivo de pared, o a un lado de uno de cielo."""
    if not catalogo().tipos[d.tipo].muro:
        return d.posicion[0] + metros * 0.75, d.posicion[1] + metros * 0.5
    g = math.radians(d.rotacion_grados)
    return d.posicion[0] - math.sin(g) * metros, d.posicion[1] + math.cos(g) * metros


def _cuerpo(d: Dispositivo) -> Punto:
    """El centro del símbolo, a donde llega el cable."""
    return _hacia(d, 0.11) if catalogo().tipos[d.tipo].muro else d.posicion


def _de_luces(d: Dispositivo) -> bool:
    return clase(d.tipo) in ("luz", "apagador")


def _capa_de(d: Dispositivo) -> str:
    """La de la tubería que llega a esa salida."""
    return "circuitos-luces" if _de_luces(d) else "circuitos-tomas"


def _marcas(z: Lienzo, a: Punto, b: Punto, cuantos: int | None, capa: str, curva: float = 0.1) -> bool:
    """Una raya por conductor sobre el tramo de tubería: fases, neutro, retornos y, con su símbolo en la punta, la tierra. Dice si cupieron."""
    largo = math.dist(a, b)
    if not cuantos or largo < 0.07 * cuantos + 0.2:
        return False
    u = (b[0] - a[0]) / largo, (b[1] - a[1]) / largo
    n = (-u[1], u[0]) if u[0] < 0 or (u[0] == 0 and u[1] > 0) else (u[1], -u[0])  # hacia abajo en el papel
    x, y = (a[0] + b[0]) / 2 + u[1] * largo * curva, (a[1] + b[1]) / 2 - u[0] * largo * curva

    def q(s: float, r: float) -> Punto:
        return x + u[0] * s + n[0] * r, y + u[1] * s + n[1] * r
    for i in range(cuantos):
        s, tierra = (i - (cuantos - 1) / 2) * 0.07, i == cuantos - 1
        z.linea(q(s, -0.09), q(s, 0.13 if tierra else 0.09), capa=capa)
        for k, m in enumerate((0.05, 0.033, 0.016) if tierra else ()):
            z.linea(q(s - m, 0.13 + 0.018 * k), q(s + m, 0.13 + 0.018 * k), capa=capa)
    return True


def _borde(d: Dispositivo) -> float:
    """Desde el centro del símbolo hasta donde empieza la tubería."""
    return 0.13 if clase(d.tipo) == "apagador" else 0.1


class _Planta:
    """Lo eléctrico de un nivel, como en los planos de la oficina: la tubería en arcos de salida a salida y hasta los apagadores, con una raya por
    conductor; en la punta de la flecha de cada circuito, su tablero y sus espacios; y una letra que une cada apagador con sus luces."""

    def __init__(self, z: Lienzo, p: Proyecto, n: Nivel, bloques: dict[str, str], tramos: dict, mando: Control, textos: list, ocultas: tuple[str, ...] = ()):
        """`ocultas`: las capas que van en el otro plano, el de luces o el de tomacorrientes."""
        self.z, self.p, self.n, self.bloques, self.tramos, self.mando = z, p, n, bloques, tramos, mando
        self.todos = {d.id: d for d in p.dispositivos}
        self.ocultas, self.aqui = ocultas, {i: d for i, d in self.todos.items() if d.nivel_id == n.id}
        self.suyos = {i: d for i, d in self.aqui.items() if catalogo().tipos[d.tipo].capa not in ocultas}
        self.piso = {x.id: i for i, x in enumerate(p.niveles)}
        self.circuitos, self.tableros, self.ocupado = {c.id: c for c in p.circuitos}, {t.id: t for t in p.tableros}, Ocupado()
        condiciones = con_supuestos(p.requisitos.condiciones)[0]
        # Los rótulos tampoco deben tapar los del original ni las paredes.
        t = del_archivo(n)
        for x0, y0, x1, y1 in textos:
            q = [t(c) for c in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
            xs, ys = zip(*q)
            self.ocupado.poner((sum(xs) / 4, sum(ys) / 4), max(xs) - min(xs), max(ys) - min(ys), TEXTO)
        for r in (r for r in p.recintos if r.nivel_id == n.id):
            for a, b in zip(r.poligono, [*r.poligono[1:], r.poligono[0]]):
                self.ocupado.por(arco(a, b, 0, max(1, round(math.dist(a, b) / 0.1))))
        self.motor = Motor(p.requisitos.servicio, condiciones)

    def dibujar(self) -> None:
        self.simbolos()
        self.tubos()
        self.de_apagadores()
        self.llegadas()
        self.rotulos()
        self.acometida()

    def simbolos(self) -> None:
        tipos = catalogo().tipos
        for d in self.suyos.values():
            t = tipos[d.tipo]
            self.z.simbolo(self.bloques[d.tipo], d.posicion, d.rotacion_grados, t.capa, {
                "ID": d.id, "CIRCUITO": d.circuito_id or "", "ALTURA": "" if d.altura_m.valor is None else f"{d.altura_m.valor:g}",
                "PROTECCION": "GFCI" if self.gfci(d) else "", "SIMBOLO": rotulo_de(d.tipo)})
            self.ocupado.poner(_cuerpo(d), 0.24, 0.24, SIMBOLO)
            if t.simbolo.texto and t.simbolo.texto_en[1] > 0.2:
                self.ocupado.poner(_hacia(d, t.simbolo.texto_en[1]), 0.22, 0.14, SIMBOLO)
        for t in (t for t in self.p.tableros if t.nivel_id == self.n.id and t.posicion and t.id != unidades.PANEL):
            self.z.simbolo(self.bloques["tablero"], t.posicion, t.rotacion_grados, "tablero", {"ID": unidades.rotulo(t.id)})
            g = math.radians(t.rotacion_grados)
            self.ocupado.poner((t.posicion[0] - math.sin(g) * 0.06, t.posicion[1] + math.cos(g) * 0.06), 0.14 + 0.28 * abs(math.cos(g)), 0.14 + 0.28 * abs(math.sin(g)), SIMBOLO)
            nombre = unidades.rotulo(t.id)
            w, h = ancho(nombre, 0.2), 0.2
            c = self.ocupado.mejor([(t.posicion[0] - math.sin(g) * m, t.posicion[1] + math.cos(g) * m) for m in (0.3, 0.4, 0.5)] + alrededor(t.posicion, w, h, 0.25), w, h)
            self.z.texto(nombre, c, 0.2, "tablero", TA.MIDDLE_CENTER)
            self.otros_tableros(t)

    def otros_tableros(self, t) -> None:
        """Lo que une dos tableros de distinta planta es una flecha en cada una."""
        if t.alimentado_por == unidades.PANEL and (panel := self.tableros[unidades.PANEL]).posicion:
            self.flecha(t.posicion, panel.posicion, f"VIENE DE {panel.id}", "tablero", 0.15)
        for otro in self.p.tableros:
            if otro.id == unidades.PANEL:
                continue
            if otro.posicion and otro.nivel_id != self.n.id and (otro.alimentado_por == t.id or t.alimentado_por == otro.id):
                g, q = math.radians(t.rotacion_grados + 45), otro.posicion
                if math.dist(q, t.posicion) < 0.8:  # uno encima del otro: la flecha sale hacia el cuarto
                    q = t.posicion[0] - math.sin(g), t.posicion[1] + math.cos(g)
                self.flecha(t.posicion, q, f"{'VA A' if otro.alimentado_por == t.id else 'VIENE DE'} {unidades.rotulo(otro.id)}", "tablero", 0.15)

    def gfci(self, d: Dispositivo) -> bool:
        r = self.p.resultados.dispositivos.get(d.id)
        return bool(r and r.falla_tierra and r.falla_tierra.valor)

    def tubo(self, a: Punto, b: Punto, capa: str, cuantos: int | None, circuito: str | None, curva: float = 0.2) -> None:
        self.z.arco(a, b, capa, curva)
        puntos = arco(a, b, curva)
        self.ocupado.por(puntos)
        self.marcas(a, b, capa, cuantos, circuito, curva / 2)

    def marcas(self, a: Punto, b: Punto, capa: str, cuantos: int | None, circuito: str | None, curva: float) -> None:
        if not _marcas(self.z, a, b, cuantos, capa, curva):
            return
        largo = math.dist(a, b)
        c = (a[0] + b[0]) / 2 + (b[1] - a[1]) * curva, (a[1] + b[1]) / 2 - (b[0] - a[0]) * curva
        self.ocupado.poner(c, 0.3, 0.3, RAYAS)
        if mayor := self.tubo_mayor(circuito, cuantos):  # los retornos no caben en el del circuito
            u = (b[1] - a[1]) / largo, (a[0] - b[0]) / largo
            q = self.ocupado.mejor([(c[0] + s * u[0] * 0.3, c[1] + s * u[1] * 0.3) for s in (-1, 1, -1.5, 1.5)], ancho(mayor, 0.08), 0.1)
            self.z.texto(mayor, q, 0.08, capa.replace("circuitos", "textos"), TA.MIDDLE_CENTER)

    def tubo_mayor(self, circuito: str | None, cuantos: int | None) -> str:
        """El tubo de un tramo con más conductores que su circuito, si tiene que ser más grande."""
        r = self.p.resultados.circuitos.get(circuito)
        if not r or not cuantos or not (r.tubo and r.tubo.valor and r.conductores_totales and r.conductores_totales.valor) or cuantos <= r.conductores_totales.valor:
            return ""
        tubo, _ = self.motor.tubo(self.motor.ramal, [r.calibre_fase.valor] * (cuantos - 1) + [r.calibre_tierra.valor])
        return "" if tubo == r.tubo.valor else f"TUBO {tubo or cuadros.REVISAR}"

    def llega(self, a: Dispositivo, b: Dispositivo) -> tuple[Punto, Punto]:
        """Las puntas de la tubería entre dos salidas, sin pisar los símbolos."""
        p, q = _cuerpo(a), _cuerpo(b)
        largo = math.dist(p, q)
        r, s = _borde(a), _borde(b)
        if largo <= 1.2 * (r + s):
            return p, q
        x, y = (q[0] - p[0]) / largo, (q[1] - p[1]) / largo
        return (p[0] + x * r, p[1] + y * r), (q[0] - x * s, q[1] - y * s)

    def cuantos(self, c: str, desde: str, hasta: str) -> int | None:
        r = self.p.resultados.circuitos[c].conductores_totales
        return r.valor + self.mando.retornos.get((desde, hasta), 0) if r and r.valor else None

    def tubos(self) -> None:
        for c, lista in self.tramos.items():
            for desde, hasta, _ in lista:
                a, b = self.aqui.get(desde), self.aqui.get(hasta)
                if a and b and (capa := _capa_de(b)) not in self.ocultas:
                    self.tubo(*self.llega(a, b), capa, self.cuantos(c, desde, hasta), c)

    def de_apagadores(self) -> None:
        """El tubo de cada apagador, con la fase, los retornos o viajeros y la tierra."""
        if "circuitos-luces" in self.ocultas:
            return
        for i, (luz, cuantos) in self.mando.bajadas.items():
            s, x = self.todos[i], self.todos[luz]
            if s.nivel_id == x.nivel_id == self.n.id:
                self.tubo(*self.llega(s, x), "circuitos-luces", cuantos, x.circuito_id, 0.35)
                continue
            for a, b, dice in ((s, x, f'"{self.mando.letras[luz]}"'), (x, s, f'"S {self.mando.apagadores[i]}"')):
                if a.nivel_id == self.n.id:
                    self.salto(a, b, dice, "circuitos-luces", cuantos, x.circuito_id)

    def salto(self, a: Dispositivo, b: Dispositivo, dice: str, capa: str, cuantos: int | None, circuito: str) -> None:
        """La tubería que sigue en otra planta."""
        q = _cuerpo(a)
        hacia = b.posicion if math.dist(q, b.posicion) > 0.5 else _hacia(a, 1.1)
        verbo = "SUBE A" if self.piso[b.nivel_id] > self.piso[a.nivel_id] else "BAJA A"
        self.flecha(q, hacia, f"{verbo} {dice}", capa, _borde(a), cuantos, circuito)

    def llegadas(self) -> None:
        """La flecha de cada circuito hacia su tablero, con el tablero y los espacios que ocupa."""
        for c, lista in self.tramos.items():
            t, dice = self.tableros[self.circuitos[c].tablero_id], cuadros.llegada(self.circuitos[c])
            for desde, hasta, _ in lista:
                b, a = self.todos[hasta], self.todos.get(desde)
                capa, cuantos = _capa_de(b), self.cuantos(c, desde, hasta)
                if capa in self.ocultas:
                    continue
                if desde == TABLERO and hasta in self.aqui and t.posicion:
                    self.flecha(_cuerpo(b), t.posicion, dice, capa, _borde(b), cuantos, c, caja=True)
                elif a and a.nivel_id != b.nivel_id:
                    for x, y in ((a, b), (b, a)):
                        if x.id in self.aqui:
                            self.salto(x, y, dice, capa, cuantos, c)

    def flecha(self, a: Punto, hacia: Punto, texto: str, capa: str, borde: float, cuantos: int | None = None, circuito: str | None = None, caja: bool = False) -> None:
        """Un arco con su punta y su rótulo, hacia un lado o un poco más allá si ahí tapa algo."""
        alto = 0.13 if caja else 0.1
        w, h = ancho(texto, alto) + 0.1, alto + 0.08
        g = math.atan2(hacia[1] - a[1], hacia[0] - a[0])
        cerca = min(max(math.dist(a, hacia) * 0.6, 0.6), 0.9)

        def puntas(giro: float, r: float) -> tuple[Punto, Punto, Punto]:
            u = math.cos(g + giro), math.sin(g + giro)
            fin = a[0] + u[0] * r, a[1] + u[1] * r
            # El rótulo toca la punta con el borde, no con el centro.
            m = min(w / 2 / abs(u[0]) if abs(u[0]) > 1e-9 else 9, h / 2 / abs(u[1]) if abs(u[1]) > 1e-9 else 9) + 0.04
            return (a[0] + u[0] * borde, a[1] + u[1] * borde), fin, (fin[0] + u[0] * m, fin[1] + u[1] * m)

        def costo(x: tuple[float, float]) -> float:
            ini, fin, c = puntas(*x)
            return self.ocupado.costo(c, w, h) + sum(self.ocupado.costo(q, 0.06, 0.06) for q in arco(ini, fin, 0.12, 8)[2:]) + abs(x[0]) + 2 * (x[1] - cerca)
        ini, fin, c = puntas(*min(((math.radians(k), r) for r in (cerca, cerca + 0.35) for k in (0, 25, -25, 50, -50, 80, -80, 120, -120, 160)), key=costo))
        curva = arco(ini, fin, 0.12)
        x, y = curva[-1][0] - curva[-3][0], curva[-1][1] - curva[-3][1]
        largo = math.hypot(x, y)
        u = x / largo, y / largo
        base = fin[0] - u[0] * 0.12, fin[1] - u[1] * 0.12
        self.z.arco(ini, base, capa, 0.12)
        self.z.relleno([fin, (base[0] - u[1] * 0.045, base[1] + u[0] * 0.045), (base[0] + u[1] * 0.045, base[1] - u[0] * 0.045)], capa)
        self.ocupado.por(curva)
        self.ocupado.poner(c, w, h, ROTULO)
        self.z.texto(texto, c, alto, capa, TA.MIDDLE_CENTER)
        if caja:
            self.z.linea((c[0] - w / 2, c[1] - h / 2), (c[0] + w / 2, c[1] - h / 2), (c[0] + w / 2, c[1] + h / 2), (c[0] - w / 2, c[1] + h / 2), capa=capa, cerrar=True)
        self.marcas(ini, base, capa, cuantos, circuito, 0.06)

    def rotulos(self) -> None:
        """La letra de cada luz y apagador, la sigla de los equipos, GFCI y las alturas que hay que decir."""
        habituales, tipos = cuadros.alturas(self.p), catalogo().tipos
        for d in self.suyos.values():
            t = tipos[d.tipo]
            letras, renglones = self.mando.letras.get(d.id) or self.mando.apagadores.get(d.id), []
            if letras:
                renglones.append((letras, 0.12))
            if t.clase in ("equipo", "toma") and (sigla := cuadros.sigla(self.p, d)):
                renglones.append((sigla, 0.1))
            if self.gfci(d):
                renglones.append(("GFCI", 0.09))
            if (m := d.altura_m.valor) is not None and t.muro and (m != habituales[d.tipo] or d.tipo in ALTURA_A_LA_VISTA):
                renglones.append((f"{cuadros.numero(m, 2)} m S.N.P.T.", 0.08))
            if not renglones:
                continue
            w, h = max(ancho(*x) for x in renglones), sum(alto * 1.4 for _, alto in renglones)
            lugares, g = alrededor(_cuerpo(d), w, h, 0.15), math.radians(d.rotacion_grados)
            if t.muro:  # del mismo lado de la pared
                lugares = [q for q in lugares if (d.posicion[0] - q[0]) * math.sin(g) + (q[1] - d.posicion[1]) * math.cos(g) > 0.02] or lugares
            c = self.ocupado.mejor(lugares, w + 0.05, h)
            capa, q = "textos-luces" if _de_luces(d) else "textos-tomas", _cuerpo(d)
            borde = min(max(q[0], c[0] - w / 2), c[0] + w / 2), min(max(q[1], c[1] - h / 2), c[1] + h / 2)
            if (aparte := math.dist(q, borde)) > 0.25:  # quedó lejos: una línea dice de quién es
                self.z.linea((q[0] + (borde[0] - q[0]) * 0.1 / aparte, q[1] + (borde[1] - q[1]) * 0.1 / aparte), borde, capa=capa)
            y = c[1] + h / 2
            for s, alto in renglones:
                self.z.texto(s, (c[0], y - alto * 0.7), alto, capa, TA.MIDDLE_CENTER)
                y -= alto * 1.4

    def acometida(self) -> None:
        z, t = self.z, self.p.tableros[0]
        medidor = next((d for d in self.suyos.values() if d.tipo == "medidor"), None)
        if medidor and es_edificio(self.p):
            z.texto(f"{unidades.PANEL}, PANEL DE MEDIDORES", _hacia(medidor, 0.75), LETRA, "tablero", TA.MIDDLE_CENTER)
        elif medidor and t.nivel_id == self.n.id and t.posicion:
            a, b = _cuerpo(medidor), t.posicion
            z.linea(a, (b[0], a[1]), b, capa="tablero", grosor=50, tipo="DASHED")
            z.texto("ACOMETIDA", ((a[0] + b[0]) / 2, a[1] + 0.12), LETRA, "tablero", TA.MIDDLE_CENTER)
        elif not medidor and t.nivel_id == self.n.id and "tomas" not in self.ocultas and not es_edificio(self.p) and not getattr(self.p, "unidad", None):
            self.pedestal(t)

    def pedestal(self, t) -> None:
        """No se sabe dónde está la calle: el pedestal va al pie de la planta y el texto dice dónde se construye.
        A más de 1 m, para que al volver a leer el plano no parezca un medidor ya ubicado."""
        z, amperios = self.z, self.p.resultados.tableros[t.id].interruptor_a.valor
        c = cargar().por_id["criterio-acometida"].parametros
        dice = ("PEDESTAL DE CONCRETO CON EL MEDIDOR Y EL INTERRUPTOR", f"PRINCIPAL 2P-{cuadros.numero(amperios)}{' A' if amperios else ''}. SE UBICA FRENTE A LA CALLE,", f"A NO MÁS DE {c['propiedad_m']} m DE LA LÍNEA DE PROPIEDAD.")
        puntos = [q for r in self.p.recintos if r.nivel_id == self.n.id for q in r.poligono]
        x0, x1, y0 = min(q[0] for q in puntos), max(q[0] for q in puntos), min(q[1] for q in puntos)
        w, h = 0.6 + max(ancho(s, LETRA) for s in dice), 0.55
        x, y = self.ocupado.mejor([(x0 + w / 2 + k * 0.5, y0 - 1.4 - 0.25 * j) for j in range(2) for k in range(max(1, int((x1 - x0 - w) / 0.5) + 1))], w, h)
        x -= w / 2
        z.linea((x, y - 0.25), (x + 0.5, y - 0.25), (x + 0.5, y + 0.25), (x, y + 0.25), capa="tablero", cerrar=True, grosor=50)
        z.circulo((x + 0.25, y), 0.16, "tablero")
        z.texto("M", (x + 0.25, y), 0.14, "tablero", TA.MIDDLE_CENTER)
        for i, s in enumerate(dice):
            z.texto(s, (x + 0.6, y + 0.17 - 0.17 * i), LETRA, "tablero")
        self.ocupado.poner((x + w / 2, y), w, h, ROTULO)


# --- Cuadros ---


def _tabla(z: Lienzo, x: float, y: float, titulo: str, filas: list[list[str]], anchos: list[float], cabeza: bool = False, bloques: dict | None = None) -> float:
    """Dibuja hacia abajo desde `y` y devuelve dónde termina."""
    z.texto(titulo, (x, y - 0.12), LETRA * 1.4, "cuadros")
    y -= 0.3
    alto, total = FILA * (1.6 if bloques else 1), sum(anchos)
    for i in range(len(filas) + 1):
        z.linea((x, y - i * alto), (x + total, y - i * alto), capa="cuadros")
    cx = x
    for k, uno in enumerate([0, *anchos]):
        cx += uno
        z.linea((cx, y), (cx, y - len(filas) * alto), capa="cuadros")
        for i, f in enumerate(filas):
            if k == len(anchos):
                continue
            s, cy = f[k], y - (i + 0.5) * alto
            if bloques and k == 0 and s in bloques:
                z.simbolo(bloques[s], (cx + anchos[0] / 2, cy - (0.12 if catalogo().tipos[s].muro else 0)), 0, catalogo().tipos[s].capa)
                if letra := rotulo_de(s):  # la que no cabe arriba va a un lado
                    (_, ty), h = catalogo().tipos[s].simbolo.texto_en, catalogo().tipos[s].simbolo.texto_alto
                    afuera = ty > 0.2
                    if s == "caja-telecom":  # tan ancha que solo cabe encima
                        z.texto(letra, (cx + anchos[0] / 2, cy + 0.09), 0.1, catalogo().tipos[s].capa, TA.MIDDLE_CENTER)
                        continue
                    z.texto(letra, (cx + anchos[0] / 2 + (0.13 if afuera else 0), cy + (0 if afuera else ty - 0.12 if catalogo().tipos[s].muro else ty)), 0.1 if afuera else h,
                            catalogo().tipos[s].capa, TA.MIDDLE_LEFT if afuera else TA.MIDDLE_CENTER)
                    if s == "apagador-3v":
                        z.texto("3", (cx + anchos[0] / 2 + 0.12, cy - 0.04), 0.1, "apagadores")
                continue
            if bloques and k == 0 and s in cuadros.TRAZOS:
                _trazo(z, bloques, s, cx + anchos[0] / 2, cy)
                continue
            if not s:
                continue
            # Un texto largo se estrecha para no salir de su columna.
            cabe = (anchos[k] - 0.1) / (len(s) * LETRA * 0.95)
            z.texto(s, (cx + 0.05, cy), LETRA, "cuadros", color=ROJO if cuadros.REVISAR in s else 256, ancho=round(min(1, cabe), 2))
    return y - len(filas) * alto


def _trazo(z: Lienzo, bloques: dict, cual: str, x: float, y: float) -> None:
    """Lo que la simbología explica y no es un aparato."""
    if cual == "tuberia":
        z.linea((x - 0.35, y), (x + 0.35, y), capa="circuitos-luces")
        _marcas(z, (x - 0.35, y), (x + 0.35, y), 3, "circuitos-luces", 0)
    elif cual == "llegada":
        z.linea((x - 0.32, y - 0.09), (x + 0.32, y - 0.09), (x + 0.32, y + 0.09), (x - 0.32, y + 0.09), capa="circuitos-luces", cerrar=True)
        z.texto("TA/ 1", (x, y), 0.12, "circuitos-luces", TA.MIDDLE_CENTER)
    else:
        z.simbolo(bloques["luz"], (x - 0.15, y), 0, "luces")
        z.texto("A", (x + 0.05, y), 0.12, "textos-luces")


ANCHOS = [0.55, 0.55, 3.2, 1.05, 1.05, 0.45, 0.65, 0.95, 1.05, 1.25, 1.05, 1.5, 1.05, 0.65, 0.85, 1.35]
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
    return ALTO_MARCA + primero + tableros + 0.8 + (1 + len(cuadros.simbologia(p)) + len(cuadros.TRAZOS)) * FILA * 1.6 + 0.2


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
        titulo = f"TABLERO {unidades.rotulo(t.id)}, 120/240 V, 1 FASE, 3 HILOS"
        titulo += f", {plantas[t.nivel_id]}{f', VIENE DE {unidades.rotulo(t.alimentado_por)}' if t.alimentado_por else ''}" if len(p.tableros) > 1 else ""
        y = _tabla(z, 0, y - 0.5, titulo, [cuadros.CIRCUITOS, *cuadros.de_circuitos(p, condiciones, t), *cuadros.sin_circuito(p, condiciones, t)], ANCHOS)
        y = _tabla(z, 0, y - 0.2, "", [list(f) for f in cuadros.del_tablero(p, condiciones, t)], [4.3, 8.4])
    _tabla(z, 0, y - 0.5, "SIMBOLOGÍA", [cuadros.SIMBOLOGIA, *cuadros.simbologia(p), *([k, v, *['-'] * 4] for k, v in cuadros.TRAZOS.items())], [0.8, 6.4, 1.2, 1.7, 1.7, 1.7], bloques=bloques)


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


def _notas(z: Lienzo, x: float, y: float, notas: list[str], ancho: float, titulo: str = "NOTAS") -> float:
    z.texto(titulo, (x, y - 0.12), LETRA * 1.4, "cuadros")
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
    propias[p.niveles[0].archivo_id] += 3 + len(_hojas(p, con_supuestos(p.requisitos.condiciones)[0])) + (not u.vacia)
    lista = list(propias)
    return Cajetin(u, sum(propias[a] for a in lista[:lista.index(archivo_id)]), sum(propias.values()))


def _debajo(ocupado: list, zona: Zona, ancho: float, alto: float) -> float:
    """Dónde poner el título de una planta sin tapar lo que haya debajo."""
    y = zona.y0 - 0.3 / zona.f
    for _, a, _, b in sorted((c for c in ocupado if c[0] < zona.x0 + ancho and c[2] > zona.x0 and c[1] < zona.y0), key=lambda c: -c[3]):
        if b > y - alto and a < y:
            y = a - 0.2 / zona.f
    return y if zona.y0 - y < 6 / zona.f else zona.y0 - 0.3 / zona.f


def _plantas(doc: Drawing, p: Proyecto, niveles: list[Nivel], capas: dict[str, str], estilo: str, bloques: dict[str, str], ocupado: list) -> dict[tuple[str, str], Zona]:
    """Las luces van sobre la planta original y los tomacorrientes en una copia a la derecha, como en los planos de la oficina."""
    tramos, originales, msp = rutas(p), list(doc.modelspace()), doc.modelspace()
    mando, propios, zonas = control(p, tramos), textos(doc), {n.id: de_planta(p, n) for n in niveles}
    partes = {k: piezas_de(originales, (z.x0, z.y0, z.x1, z.y1)) for k, z in zonas.items()}
    salida = {}
    for cual, ocultas in OCULTAS.items():
        for n in niveles:
            z, f, t, dx = zonas[n.id], n.metros_por_unidad.valor, al_archivo(n), 0.0
            if salida.keys() >= {(n.id, x) for x in OCULTAS if x != cual}:  # la original ya se usó
                piezas, (x0, y0, x1, y1) = partes[n.id]
                # Después de las plantas que estén cerca, para que queden las de luces y luego las de tomacorrientes.
                libre = max(c[2] for _, c in partes.values() if c[0] - x1 < 2 * (x1 - x0))
                x = espacio_libre(ocupado, libre + 1.5 / f, y0 - 1.5 / f, y1, x1 - x0, 1.5 / f)
                dx = x - x0
                copiar(doc, piezas, dx)
                ocupado.append((x, y0, x + x1 - x0, y1))
            zona = salida[n.id, cual] = z.corrida(dx)
            _Planta(Lienzo(doc, capas, estilo, lambda q, t=t, dx=dx: (t(q)[0] + dx, t(q)[1]), f, math.radians(n.rotacion_grados)),
                    p, n, bloques, tramos, mando, propios, ocultas).dibujar()
            ancho_titulo = 0.95 * 0.25 / f * len(titulo_de(n, cual))
            y = _debajo(ocupado, zona, ancho_titulo, 0.9 / f)
            for s, alto, baja, capa in ((titulo_de(n, cual), 0.25, 0.25, "textos-tomas" if "textos-luces" in ocultas else "textos-luces"), (MARCA, 0.2, 0.65, "borrador")):
                msp.add_text(s, height=alto / f, dxfattribs={"layer": capas[capa], "style": estilo}).set_placement((zona.x0, y - baja / f))
            ocupado.append((zona.x0, y - 0.9 / f, max(zona.x1, zona.x0 + ancho_titulo), zona.y1))
    return salida


def agregar_electrico(doc: Drawing, p: Proyecto, archivo_id: str, u: Ubicacion | None = None) -> None:
    """Solo agrega: capas, bloques, la copia de la planta y entidades nuevas. Lo que ya estaba no se toca."""
    niveles = [n for n in p.niveles if n.archivo_id == archivo_id and n.metros_por_unidad.valor]
    if not niveles or not p.tableros:
        raise ValueError("La revisión no tiene un diseño para este archivo")
    u = u or Ubicacion()
    datos, ocupado = _cajetin(p, archivo_id, u), cajas(doc)
    if not doc.linetypes.has_entry("DASHED"):
        doc.linetypes.add("DASHED", [0.75, 0.5, -0.25])
    estilo, capas = crear_estilo(doc), crear_capas(doc)
    bloques = crear_bloques(doc, estilo)
    plantas = _plantas(doc, p, niveles, capas, estilo, bloques, ocupado)
    if p.niveles[0].archivo_id != archivo_id:
        agregar_laminas(doc, p, niveles, capas, estilo, datos, plantas)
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
    fin = fondo + 0.4 + detalles.ALTO_CONEXION
    ex = espacio_libre(ocupado, libre, y1 - fin / f, y1, ANCHO_DETALLES / f, 1 / f)
    for dibujo, qx, qy in ((detalles.acometida, 0, 0), (detalles.puesta_a_tierra, 0, detalles.ALTO + 0.4), *([] if edificio else [(telecom.dibujar, 14.2, 0)]),
                            (detalles.zanja, 14.2, a_un_lado), (detalles.conexion_apagador, 0, fondo + 0.4), (detalles.conexion_toma, 14.2, fondo + 0.4)):
        dibujo(Lienzo(doc, capas, estilo, lambda q, qx=qx, qy=qy: (ex + (q[0] + qx) / f, y1 + (q[1] - qy) / f), f), p)
    propias.append(("DETALLES" if edificio else "DETALLES Y TELECOMUNICACIONES", Zona(ex - 0.2 / f, y1 - (fin + 0.2) / f, ex + ANCHO_DETALLES / f, y1 + 0.2 / f, f), True))
    patrones, notas = detalles.de_patron(p), cuadros.notas_de_obra(p)
    medio = detalles.ALTO_PATRON * math.ceil(len(patrones) / 2)
    fin = medio + _alto_notas(notas, ANCHO_DETALLES)
    ox = espacio_libre(ocupado, ex + (ANCHO_DETALLES + 2) / f, y1 - fin / f, y1, ANCHO_DETALLES / f, 1 / f)
    for i, dibujo in enumerate(patrones):
        dibujo(Lienzo(doc, capas, estilo, lambda q, qx=14.2 * (i % 2), qy=detalles.ALTO_PATRON * (i // 2): (ox + (q[0] + qx) / f, y1 + (q[1] - qy) / f), f), p)
    _notas(Lienzo(doc, capas, estilo, lambda q: (ox + q[0] / f, y1 + q[1] / f), f), 0, -medio, notas, ANCHO_DETALLES, "PUNTOS OBLIGATORIOS EN LA OBRA")
    propias.append(("DETALLES Y NOTAS DE OBRA", Zona(ox - 0.2 / f, y1 - (fin + 0.2) / f, ox + ANCHO_DETALLES / f, y1 + 0.2 / f, f), True))
    if not u.vacia:
        ux = espacio_libre(ocupado, ox + (ANCHO_DETALLES + 2) / f, y1 - croquis.ALTO / f, y1, croquis.ANCHO / f, 1 / f)
        z = Lienzo(doc, capas, estilo, lambda q: (ux + q[0] / f, y1 + q[1] / f), f)
        croquis.dibujar(z, u)
        abajo = _tabla(z, croquis.LADO + 1.6, -0.5, "LOCALIZACIÓN", croquis.cuadro(u), [2.2, 5.2])
        _notas(z, croquis.LADO + 1.6, abajo - 0.4, croquis.notas(u), 7.4)
        propias.append(("UBICACIÓN", Zona(ux - 0.2 / f, y1 - croquis.ALTO / f, ux + croquis.ANCHO / f, y1, f), True))
    agregar_laminas(doc, p, niveles, capas, estilo, datos, plantas,
                    Zona(x + (ANCHO - 6.1) / f, arriba - (0.5 + 14 * FILA) / f, x + (ANCHO + 0.1) / f, arriba, f), propias)


def escribir_electrico(original: Path, p: Proyecto, archivo_id: str, salida: Path, u: Ubicacion | None = None) -> None:
    with abrir(original) as lectura:
        agregar_electrico(lectura.doc, p, archivo_id, u)
        lectura.doc.saveas(salida)
