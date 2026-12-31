"""Calcula circuitos y tableros a partir de sus cargas. Todos los valores de la norma vienen de las reglas.

Criterios conservadores: el conductor soporta la protección completa, el neutro es igual a las fases, la caída usa la
resistencia en corriente continua a 75 °C y cada circuito va solo en su tubo.
"""
import math
from collections.abc import Iterable
from dataclasses import dataclass

from electricos import unidades
from electricos.calc.reglas import Reglas, cargar
from electricos.modelo import (Circuito, Condiciones, Dato, Resultado, Resultados, ResultadosCircuito, ResultadosTablero,
                               Servicio, Tablero, Validacion)

PIES_POR_KM = 3280.84
SIN_NEUTRO = "no lleva"
GENERALES = ("general", "iluminacion", "tomas-cocina", "lavanderia")
SIN_CARGA = ("bano", "incluida", "exteriores", "prevista")  # su carga ya está contada en los generales, o todavía no existe
APARTE = ("bano", "exteriores", "prevista")  # no salen en la suma de lo conectado
PLACA = ("motor", "climatizacion")
FIJOS = ("fijo", "calentador")
BIEN = ("El programa no encontró problemas", "Están todos los circuitos mínimos")  # lo que dice una comprobación sin nada que corregir
AISLAMIENTO = {"TW": 60, "THW": 75, "THWN": 75, "THWN-2": 90, "THHN": 90, "THHN/THWN-2": 90, "XHHW-2": 90, "RHW-2": 90}


@dataclass(frozen=True)
class Cable:
    material: Dato
    aislamiento: Dato

    @property
    def tabla(self) -> str:
        return self.material.valor if self.material.valor in ("cobre", "aluminio") else "cobre"

    @property
    def nombre(self) -> str:
        return (self.aislamiento.valor or "").upper().replace(" ", "")


class Motor:
    def __init__(self, servicio: Servicio, condiciones: Condiciones, reglas: Reglas | None = None):
        self.r, self.servicio, self.cond = reglas or cargar(), servicio, condiciones
        c = condiciones
        self.ramal = Cable(c.material_conductor, c.aislamiento)
        self.acometida = Cable(*(d if d.valor else igual for d, igual in ((c.material_acometida, c.material_conductor), (c.aislamiento_acometida, c.aislamiento))))

    # --- Piezas ---

    def protege(self, amperios: float) -> int | None:
        return next((v for v in self.r.valor("protecciones-normalizadas", "valores") if v >= amperios - 1e-9), None)

    def protege_motor(self, amperios: float) -> int | None:
        """La mayor sin pasar del tope, para que arranque. Los equipos pequeños llevan la usual."""
        m = self.r.por_id["motores"].parametros
        menor = self.protege(max(amperios * m["factor"], m["proteccion_min_a"]))
        return menor and max([menor, *(v for v in self.r.valor("protecciones-normalizadas", "valores") if v <= amperios * m["proteccion_factor"])])

    def calibres(self, x: Cable) -> list[str]:
        return list(self.r.valor(f"ampacidad-{x.tabla}", "calibres"))

    def _sin_tabla(self, x: Cable) -> str | None:
        """Por qué no se puede elegir conductor, si es el caso."""
        for dato, nombre in ((x.material, "el material"), (x.aislamiento, "el aislamiento"), (self.cond.temperatura_ambiente_c, "la temperatura")):
            if dato.valor is None:
                return f"Falta {nombre} del conductor"
        if x.material.valor != x.tabla:
            return f"No hay tabla de conductores de {x.material.valor}"
        if x.nombre not in AISLAMIENTO:
            return f"No hay tabla para el aislamiento {x.aislamiento.valor}"
        if self._factor_temperatura(x) is None:
            return "Temperatura fuera de la tabla"
        return None

    def _factor_temperatura(self, x: Cable) -> float | None:
        col = self.r.valor("temperatura-ambiente", "columnas").index(AISLAMIENTO[x.nombre])
        filas = self.r.valor("temperatura-ambiente", "hasta_c")
        return next((f[col] for hasta, f in filas if self.cond.temperatura_ambiente_c.valor <= hasta), None)

    def terminal(self, amperios: float) -> int:
        """La columna que permiten los terminales de una protección."""
        t = self.r.por_id["temperatura-terminales"].parametros
        return t["columna_menor"] if amperios <= t["hasta_a"] else t["columna_mayor"]

    def capacidad(self, x: Cable, calibre: str, terminal: int) -> float:
        """Lo que soporta ese calibre, por su aislamiento a la temperatura del lugar y por los terminales."""
        columnas, tabla = (self.r.valor(f"ampacidad-{x.tabla}", k) for k in ("columnas", "calibres"))
        aislamiento, fila = AISLAMIENTO[x.nombre], tabla[calibre]
        return min(fila[columnas.index(aislamiento)] * self._factor_temperatura(x), fila[columnas.index(min(aislamiento, terminal))])

    def calibre(self, x: Cable, necesita_a: float, interruptor_a: float | None, terminal: int | None = None) -> str | None:
        """El menor calibre que soporta la corriente por aislamiento, por terminales y por protección."""
        terminal = terminal or self.terminal(interruptor_a or necesita_a)
        limites = self.r.valor("conductores-pequenos", x.tabla)
        return next((c for c in self.calibres(x) if self.capacidad(x, c, terminal) >= necesita_a - 1e-9
                     and (interruptor_a or necesita_a) <= limites.get(c, math.inf)), None)

    def caida(self, x: Cable, calibre: str, amperios: float, metros: float, volts: float) -> float:
        ohm_km = self.r.valor(f"resistencia-{x.tabla}", "calibres")[calibre][0] * PIES_POR_KM / 1000
        return 2 * amperios * ohm_km * metros / 1000 / volts * 100

    def aumentar(self, x: Cable, minimo: str, amperios: float, metros: float, volts: float) -> str | None:
        """El menor calibre desde `minimo` que respeta la caída máxima."""
        tope, calibres = self.cond.caida_maxima_pct.valor, self.calibres(x)
        return next((c for c in calibres[calibres.index(minimo):] if self.caida(x, c, amperios, metros, volts) <= tope), None)

    def tierra(self, x: Cable, interruptor_a: float, minimo: str, fase: str) -> str | None:
        areas, calibres = {c: v[1] for c, v in self.r.valor(f"resistencia-{x.tabla}", "calibres").items()}, self.calibres(x)
        base = next((c for hasta, c in self.r.valor("tierra-equipos", x.tabla) if interruptor_a <= hasta), None)
        if base is None:
            return None
        necesita = areas[base] * areas[fase] / areas[minimo]
        propuesta = next((c for c in calibres if areas[c] >= necesita - 1e-6), calibres[-1])
        return min(propuesta, fase, key=calibres.index)

    def tubo(self, x: Cable, conductores: list[str]) -> tuple[str | None, str]:
        p = self.r.por_id["llenado-tubo"].parametros
        nombre = (self.cond.canalizacion.valor or "").upper().strip()
        if not nombre:
            return None, "Falta el tipo de canalización"
        if nombre not in p["tubos"]:
            return None, f"No hay tabla para la canalización {self.cond.canalizacion.valor}"
        familias = {p["familias"].get(a) for a in x.nombre.split("/")}
        if None in familias:
            return None, f"No hay áreas para el aislamiento {x.aislamiento.valor}"
        area = sum(max(p["conductores"][f][c] for f in familias) for c in conductores)
        maximo = p["maximo"][str(min(len(conductores), 3))]
        return next((t for t, total in p["tubos"][nombre].items() if area <= total * maximo), None), "No cabe en los tubos de la tabla"

    # --- Circuitos ---

    def circuito(self, c: Circuito) -> ResultadosCircuito:
        r, cond, x = self.r, self.cond, self.ramal
        w, fp = c.carga_w.valor, cond.factor_potencia.valor
        # Corriente
        criterio = r.por_id["criterio-ramales"].parametros
        criterio = criterio if c.volts == 120 and c.uso in criterio["usos"] else None
        minimo_a, regla_minimo = r.valor("circuitos-minimos", "interruptor_min_a").get(c.uso), "circuitos-minimos"
        if criterio and c.uso not in PLACA:
            minimo_a, regla_minimo = criterio["interruptor_a"], "criterio-ramales"
        sin_carga = "No se le calcula carga propia" if c.uso == "bano" else "Es una prevista: su carga se conoce al comprar el equipo" if c.uso == "prevista" else "Falta la carga"
        amperios = w / fp / c.volts if w and fp else None
        corriente = r.resultado(None if amperios is None else round(amperios, 2), ["corriente"], [c.carga_w, cond.factor_potencia],
                                "Falta el factor de potencia" if w else sin_carga)
        entradas: list[Dato] = [c.carga_w, cond.factor_potencia]
        # Protección
        placa, reglas_i = c.uso in PLACA, ["protecciones-normalizadas"]
        diseno, falta = None, None
        if amperios is None:
            falta = corriente.motivo
        elif placa:
            diseno, reglas_i = amperios * r.valor("motores", "factor"), ["motores"]
        elif c.continua.valor is None:
            falta = "Falta saber si la carga es continua"
        else:
            diseno = amperios * (r.valor("carga-continua", "factor") if c.continua.valor else 1)
            reglas_i += ["carga-continua"]
            entradas.append(c.continua)
        if minimo_a:
            reglas_i.append(regla_minimo)
        base_a = max(diseno or 0, minimo_a or 0) if diseno or (minimo_a and w is None) else None
        if c.uso == "calentador" and c.equipo_id is None and base_a:
            base_a = max(base_a, r.valor("criterio-calentador", "interruptor_a"))
            reglas_i.append("criterio-calentador")
        if c.uso == "secadora" and c.equipo_id is None and base_a:
            base_a = max(base_a, r.valor("criterio-casa", "secadora_a"))
            reglas_i.append("criterio-casa")
        if c.uso == "prevista":
            base_a = r.valor("criterio-previstas", c.equipo_id.split("-")[1])["interruptor_a"]
            reglas_i.append("criterio-previstas")
        interruptor = None if base_a is None else self.protege_motor(amperios) if placa else self.protege(base_a)
        res_i = r.resultado(interruptor, reglas_i, () if w is None else entradas,
                            falta or "Mayor que las protecciones de la tabla")
        # Fases
        necesita = interruptor
        ampacidad, caida = f"ampacidad-{x.tabla}", ["caida-tension", f"resistencia-{x.tabla}"]
        reglas_f = [ampacidad, "temperatura-ambiente", "temperatura-terminales", "conductores-pequenos"] + (["motores"] if placa else [])
        reglas_f += ["criterio-ramales"] if criterio else []
        previos = [x.material, x.aislamiento, cond.temperatura_ambiente_c, res_i]
        problema = self._sin_tabla(x) or (None if necesita else res_i.motivo)
        minimo = None if problema else self.calibre(x, necesita, interruptor)
        if minimo and criterio:
            minimo = max(minimo, criterio["calibre"], key=self.calibres(x).index)
        fase, pct = minimo, None
        metros, tope = c.longitud_m.valor, cond.caida_maxima_pct.valor
        if minimo is None:
            problema = problema or "Mayor que los calibres de la tabla"
        elif amperios and metros and tope:
            fase = self.aumentar(x, minimo, amperios, metros, c.volts)
            problema = "Ningún calibre de la tabla respeta la caída máxima" if fase is None else None
            pct = fase and round(self.caida(x, fase, amperios, metros, c.volts), 2)
        por_caida = [c.longitud_m, cond.caida_maxima_pct]
        res_f = r.resultado(fase, reglas_f + caida, previos + por_caida, problema)
        falta_caida = ("Falta la longitud, que se conoce al ubicar los dispositivos" if metros is None else "Falta la caída máxima" if tope is None else problema or corriente.motivo)
        res_pct = r.resultado(pct, caida, [res_f, *por_caida], falta_caida)
        res_aum = r.resultado(None if pct is None else fase != minimo, caida, [res_f, *por_caida], falta_caida)
        # Neutro, tierra y tubo
        lleva = c.con_neutro.valor
        neutro = None if lleva is None else SIN_NEUTRO if not lleva else fase
        res_n = r.resultado(neutro, reglas_f, [res_f, c.con_neutro], "Falta saber si usa neutro" if lleva is None else problema)
        tierra = self.tierra(x, interruptor, minimo, fase) if interruptor and fase else None
        reglas_t = ["tierra-equipos"]
        if tierra and c.uso == "calentador" and interruptor >= r.valor("criterio-calentador", "interruptor_a"):
            tierra = max(tierra, r.valor("criterio-calentador", "tierra"), key=self.calibres(x).index)
            reglas_t.append("criterio-calentador")
        res_t = r.resultado(tierra, reglas_t, [res_i, res_f], problema)
        total = None if lleva is None else len(c.fases) + lleva + 1
        tubo, sin_tubo = None, problema or ("Falta saber si usa neutro" if lleva is None else res_t.motivo)
        if fase and tierra and lleva is not None:
            tubo, sin_tubo = self.tubo(x, [fase] * (len(c.fases) + lleva) + [tierra])
        return ResultadosCircuito(
            corriente_a=corriente, interruptor_a=res_i, calibre_fase=res_f, calibre_neutro=res_n, calibre_tierra=res_t,
            conductores_totales=r.resultado(total, ["tierra-equipos"], [c.con_neutro], "Falta saber si usa neutro"),
            tubo=r.resultado(tubo, ["llenado-tubo"], [res_f, res_n, res_t, cond.canalizacion], sin_tubo),
            caida_pct=res_pct, fase_aumentada=res_aum)

    # --- Demanda ---

    def _cocina(self, w: float) -> float:
        p = self.r.por_id["demanda-cocina"].parametros
        if w <= p["minimo_w"] or w > p["maximo_w"]:
            return w
        if w <= p["menor_w"]:
            return w * p["factor_menor"]
        de_mas = max(0, math.floor((w - p["hasta_w"]) / 1000 + 0.5))
        return p["demanda_w"] * (1 + p["aumento_por_kw"] * de_mas)

    def _cocinas(self, cargas: list[float]) -> float:
        p, n, sueltas = self.r.por_id["demanda-cocinas-varias"].parametros, len(cargas), sum(map(self._cocina, cargas))
        if n > p["hasta"] or max(cargas) > p["maximo_w"]:
            return sueltas
        kw = p["primeras_kw"][n - 1] if n <= len(p["primeras_kw"]) else p["despues_suma_kw"] + n
        de_mas = max(0, math.floor((sum(max(w, p["base_w"]) for w in cargas) / n - p["base_w"]) / 1000 + 0.5))
        return min(sueltas, kw * 1000 * (1 + p["aumento_por_kw"] * de_mas))

    def _secadoras(self, cargas: list[float]) -> float:
        p, n = self.r.por_id["demanda-secadoras-varias"].parametros, len(cargas)
        f = p["factores"]
        return sum(max(w, self.r.valor("demanda-secadora", "minimo_w")) for w in cargas) * (
            f[n - 1] if n <= len(f) else f[-1] - p["baja"] * (min(n, p["hasta"]) - len(f)))

    def por_fase(self, circuitos: list[Circuito], demandas: dict[str, float]) -> dict[str, float]:
        return {f: sum(demandas[c.id] / len(c.fases) for c in circuitos if f in c.fases) for f in "AB"}

    def cruces(self, circuitos: list[Circuito], demandas: dict[str, float]) -> tuple[dict[str, str], dict[str, float]]:
        """A qué fases de la acometida se conecta cada tablero del panel de medidores para que queden parejas.
        Así los apartamentos iguales tienen el mismo tablero. Devuelve también lo que suma cada fase."""
        total, conexion = {"A": 0.0, "B": 0.0}, {}
        for u in sorted({unidades.de_tablero(c.tablero_id) or "" for c in circuitos}):
            suya = self.por_fase([c for c in circuitos if (unidades.de_tablero(c.tablero_id) or "") == u], demandas)
            orden = min(("AB", "BA"), key=lambda o: abs(total["A"] + suya[o[0]] - total["B"] - suya[o[1]]) - 1e-6 * (o == "AB"))
            conexion[u] = orden
            total = {"A": total["A"] + suya[orden[0]], "B": total["B"] + suya[orden[1]]}
        return conexion, total

    def demanda(self, circuitos: list[Circuito]) -> tuple[dict[str, float], list[str]]:
        """Demanda en vatios de cada circuito y las reglas usadas. Todas las cargas deben tener valor."""
        r, usos = self.r, {c.uso for c in circuitos}
        reglas = ["demanda-suma"]
        unidad = {c.id: unidades.de_tablero(c.tablero_id) for c in circuitos}
        comun = {i for i, u in unidad.items() if u == unidades.COMUN}  # las luces de un pasillo común no tienen descanso
        generales = sum(c.carga_w.valor for c in circuitos if c.uso in GENERALES and c.id not in comun)
        factor_general = 1.0
        if generales:
            demanda, desde = 0.0, 0
            for hasta, f in r.valor("demanda-general", "tramos"):
                demanda += max(0, min(generales, hasta or math.inf) - desde) * f
                desde = hasta
            factor_general = demanda / generales
            reglas.append("demanda-general")
        fijos = [c for c in circuitos if c.uso in FIJOS and c.id not in comun]
        varios = len(fijos) >= r.valor("demanda-fijos", "desde")
        juntas = {}  # qué parte se cuenta de las cocinas y de las secadoras de varios apartamentos
        for uso, regla, varias in (("cocina", "demanda-cocina", self._cocinas), ("secadora", "demanda-secadora", self._secadoras)):
            if uso in usos:
                reglas.append(regla)
                if len(set(unidad.values()) - {None, unidades.COMUN}) > 1:
                    juntas[uso] = varias([c.carga_w.valor for c in circuitos if c.uso == uso]) / sum(c.carga_w.valor for c in circuitos if c.uso == uso)
                    reglas.append(f"{regla.replace('cocina', 'cocinas').replace('secadora', 'secadoras')}-varias")
        if fijos:
            reglas.append("demanda-fijos")
        placas = [c for c in circuitos if c.uso in PLACA]
        mayor = max(placas, key=lambda c: c.carga_w.valor, default=None)
        if mayor:
            reglas.append("motores")

        def una(c: Circuito) -> float:
            if c.uso in SIN_CARGA:
                return 0.0
            w = c.carga_w.valor
            if c.uso in juntas:
                return w * juntas[c.uso]
            if c.id in comun and c.uso not in PLACA:
                return w
            if c.uso in GENERALES:
                return w * factor_general
            if c.uso == "cocina":
                return self._cocina(w)
            if c.uso == "secadora":
                return max(w, r.valor("demanda-secadora", "minimo_w"))
            if c.uso in FIJOS and varios:
                return w * r.valor("demanda-fijos", "factor")
            return w * r.valor("motores", "factor") if c is mayor else w
        return {c.id: una(c) for c in circuitos}, reglas

    # --- Tableros ---

    def ohmios_en_frio(self, x: Cable, calibre: str, metros: float) -> float:
        """Ida y vuelta por las dos fases. En frío resiste menos, así que la falla es mayor."""
        c = self.r.por_id["cortocircuito"].parametros
        ohm_km = self.r.valor(f"resistencia-{x.tabla}", "calibres")[calibre][0] * PIES_POR_KM / 1000
        return 2 * ohm_km * metros / 1000 * (1 + c["coeficiente"][x.tabla] * (c["ambiente_c"] - c["referencia_c"]))

    def cortocircuito(self, disponible_a: float, ohmios: float) -> float:
        """Falla entre fases después de esa resistencia. Sumar al cuadrado es el menor valor posible de la impedancia total,
        sea cual sea el ángulo de la fuente: la corriente nunca queda corta."""
        volts = self.servicio.volts_fase_fase
        return volts / math.hypot(volts / disponible_a, ohmios)

    def tablero(self, t: Tablero, circuitos: list[Circuito]) -> ResultadosTablero:
        """`circuitos` incluye los de los tableros que cuelgan de este."""
        r, cond, fp, x = self.r, self.cond, self.cond.factor_potencia.valor, self.acometida
        principal, panel, del_panel = t.alimentado_por is None, t.id == unidades.PANEL, t.alimentado_por == unidades.PANEL
        vivienda = es_vivienda(t)
        sin_carga = [c for c in circuitos if c.carga_w.valor is None and c.uso not in SIN_CARGA]
        falta = (f"Falta la carga de: {', '.join(c.descripcion for c in sin_carga)}" if sin_carga else
                 "No tiene circuitos" if not circuitos else None)
        cargas = [c.carga_w for c in circuitos if c.uso not in SIN_CARGA]
        demandas, reglas_d = ({}, ["demanda-suma"]) if falta else self.demanda(circuitos)
        res_d = r.resultado(None if falta else round(sum(demandas.values()), 1), reglas_d, cargas, falta)
        falta = falta or (None if fp else "Falta el factor de potencia")
        amperios = None
        if not falta:
            por_fase = self.cruces(circuitos, demandas)[1] if panel else self.por_fase(circuitos, demandas)
            amperios = max(por_fase.values()) / fp / self.servicio.volts_fase_neutro
        res_a = r.resultado(None if amperios is None else round(amperios, 1), ["corriente", "demanda-suma"], [res_d, cond.factor_potencia], falta)
        regla_min, minimo_a = minimo_del_tablero(r, t)
        reglas_i = ["protecciones-normalizadas", regla_min]
        interruptor = None if falta else self.protege(max(amperios, minimo_a))
        res_i = r.resultado(interruptor, reglas_i, [res_a], falta or "Mayor que las protecciones de la tabla")
        # Alimentador
        v = r.por_id["servicio-vivienda"].parametros
        reducido = vivienda and interruptor is not None and v["desde_a"] <= interruptor <= v["hasta_a"]
        caida = ["caida-tension", f"resistencia-{x.tabla}"]
        reglas_f = [f"ampacidad-{x.tabla}", "temperatura-ambiente", *(["servicio-vivienda"] if reducido else ["temperatura-terminales", "conductores-pequenos"])]
        problema = self._sin_tabla(x) or (None if interruptor else res_i.motivo)
        minimo = None
        if not problema:
            minimo = self.calibre(x, interruptor * v["factor"], None, terminal=75) if reducido else self.calibre(x, interruptor, interruptor)
            problema = None if minimo else "Mayor que los calibres de la tabla"
        fase, pct, metros, tope = minimo, None, t.longitud_alimentador_m.valor, cond.caida_maxima_pct.valor
        if minimo and metros and tope:
            fase = self.aumentar(x, minimo, amperios, metros, self.servicio.volts_fase_fase)
            problema = None if fase else "Ningún calibre de la tabla respeta la caída máxima"
            pct = fase and round(self.caida(x, fase, amperios, metros, self.servicio.volts_fase_fase), 2)
        por_caida = [t.longitud_alimentador_m, cond.caida_maxima_pct]
        res_f = r.resultado(fase, reglas_f + caida,
                            [x.material, x.aislamiento, cond.temperatura_ambiente_c, res_i, *por_caida], problema)
        lleva = t.con_neutro.valor
        if not fase:
            tierra = None
        elif principal:
            orden = self.calibres(x).index
            tierra = next((e for hasta, e in r.valor("electrodo-tierra", x.tabla) if orden(fase) <= orden(hasta)), None)
        else:
            tierra = self.tierra(x, interruptor, minimo, fase)
        # El interruptor principal está junto al medidor: de ahí al tablero va además una tierra de equipos. La del electrodo va por fuera.
        medida = principal and not panel
        con_ella = self.tierra(x, interruptor, minimo, fase) if fase and medida else None
        tubo, sin_tubo = None, problema or ("Falta saber si lleva neutro" if lleva is None else "Falta la tierra")
        if fase and lleva is not None and (principal or tierra):
            tubo, sin_tubo = self.tubo(x, [fase] * (2 + lleva) + ([con_ella] if con_ella else [] if principal else [tierra]))
        icc = self.servicio.corriente_cortocircuito_a
        return ResultadosTablero(
            demanda_w=res_d, corriente_a=res_a, interruptor_a=res_i, calibre_fase=res_f,
            calibre_neutro=r.resultado(None if lleva is None else fase if lleva else SIN_NEUTRO, reglas_f, [res_f, t.con_neutro],
                                       "Falta saber si lleva neutro" if lleva is None else problema),
            calibre_tierra=r.resultado(tierra, ["electrodo-tierra" if principal else "tierra-equipos"], [res_f, res_i], problema),
            caida_pct=r.resultado(pct, caida, [res_f, *por_caida],
                                  "La longitud de la acometida la define la compañía eléctrica" if metros is None and panel else "Falta la longitud del alimentador, que se conoce al ubicar el tablero" if metros is None else "Falta la caída máxima" if tope is None else problema),
            capacidad_interruptiva_a=r.resultado(icc.valor or r.valor("poder-corte", "supuesta_a"), ["poder-corte"], [icc]),
            supresor_sobretensiones=r.resultado(True, ["supresor"]) if del_panel or principal and not panel else None,
            tubo=r.resultado(tubo, ["llenado-tubo"], [res_f, t.con_neutro, cond.canalizacion], sin_tubo),
            calibre_tierra_equipos=r.resultado(con_ella, ["tierra-equipos"], [res_f, res_i], problema) if medida else None)


def es_vivienda(t: Tablero) -> bool:
    """El tablero que alimenta toda una casa o todo un apartamento."""
    return t.alimentado_por is None and t.id != unidades.PANEL or t.alimentado_por == unidades.PANEL and unidades.de_tablero(t.id) != unidades.COMUN


def minimo_del_tablero(r: Reglas, t: Tablero) -> tuple[str, float]:
    """La regla que fija la menor protección de un tablero, y esa protección."""
    regla, clave = (("servicio-minimo", "minimo_a") if t.alimentado_por is None else ("criterio-edificio", "alimentador_min_a") if t.alimentado_por == unidades.PANEL
                    else ("criterio-tableros", "alimentador_min_a"))
    return regla, r.valor(regla, clave)


def ramas(tableros: list[Tablero]) -> dict[str, set[str]]:
    """Cada tablero con los que cuelgan de él."""
    hijos: dict[str | None, list[str]] = {}
    for t in tableros:
        hijos.setdefault(t.alimentado_por, []).append(t.id)

    def rama(id_: str) -> set[str]:
        return {id_}.union(*(rama(h) for h in hijos.get(id_, [])))
    return {t.id: rama(t.id) for t in tableros}


def calcular(servicio: Servicio, condiciones: Condiciones, tableros: list[Tablero], circuitos: list[Circuito],
             reglas: Reglas | None = None) -> tuple[Resultados, list[Validacion]]:
    m = Motor(servicio, condiciones, reglas)
    suyos = ramas(tableros)
    res = Resultados(circuitos={c.id: m.circuito(c) for c in circuitos},
                     tableros={t.id: m.tablero(t, [c for c in circuitos if c.tablero_id in suyos[t.id]]) for t in tableros})
    return res, list(_validar(m, tableros, circuitos, res))


def _validar(m: Motor, tableros: list[Tablero], circuitos: list[Circuito], res: Resultados) -> Iterable[Validacion]:
    r = m.r
    p = r.por_id["circuitos-minimos"].parametros
    suyos = ramas(tableros)
    for t in filter(es_vivienda, tableros):
        propios, faltan = [c for c in circuitos if c.tablero_id in suyos[t.id]], []
        for uso, cuantos in p["cantidad"].items():
            carga = p["carga_va"].get(uso, 0)
            volts = 240 if uso in ("cocina", "calentador") else 120
            hay = sum(c.uso == uso and c.volts == volts and (c.carga_w.valor or 0) >= carga for c in propios)
            if hay < cuantos:
                faltan.append(f"{uso} ({hay} de {cuantos})")
        yield r.validar("circuitos-minimos", t.id, not faltan, f"Faltan circuitos: {', '.join(faltan)}" if faltan else BIEN[1])
        yield r.validar("falla-tierra", t.id, None, "Se decide al ubicar los tomacorrientes")
        yield r.validar("falla-arco", t.id, None, "Se decide al ubicar las salidas")
    tope, de_espera = m.cond.caida_maxima_pct, {c.id for c in circuitos if c.uso == "prevista"}
    for id_, x in (*res.tableros.items(), *((k, v) for k, v in res.circuitos.items() if k not in de_espera)):
        if x.caida_pct.valor is None:
            yield r.validar("caida-tension", id_, None, x.caida_pct.motivo)
        else:
            yield r.validar("caida-tension", id_, x.caida_pct.valor <= tope.valor, f"Caída de {x.caida_pct.valor} %, máximo {tope.valor} %", [x.caida_pct, tope])
