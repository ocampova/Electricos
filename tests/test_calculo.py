"""El motor contra valores calculados a mano y publicados, no contra sí mismo.

Son comprobaciones del programa. No sustituyen los casos que aprueba un ingeniero (`test_casos_ingenieria.py`).
"""
import math

import pytest

from electricos.calc import base, reglas
from electricos.calc.motor import Motor, calcular
from electricos.modelo import (Archivo, Circuito, Condiciones, Dato, Equipo, Nivel, Positivo, Procedencia, Proporcion, Proyecto,
                               Recinto, Servicio, Tablero, Tension)


def dato(t, v, estado="confirmado"):
    return Dato[t](valor=v, estado="revisar" if v is None else estado, origen="prueba")


def servicio(icc=None):
    return Servicio(volts_fase_neutro=120, volts_fase_fase=240, fases=1, hilos=3, corriente_cortocircuito_a=dato(Positivo, icc))


def condiciones(**k):
    v = {"material_conductor": "cobre", "aislamiento": "THHN", "temperatura_ambiente_c": 30.0, "canalizacion": "PVC", "caida_maxima_pct": 3.0,
         "factor_potencia": 1.0, **k}
    tipos = {"temperatura_ambiente_c": float, "caida_maxima_pct": Positivo, "factor_potencia": Proporcion}
    return Condiciones(**{c: dato(tipos.get(c, str), x) for c, x in v.items()})


def tablero(id_="T1", padre=None, metros=None):
    return Tablero(id=id_, nivel_id="N1", posicion=None, alimentado_por=padre, longitud_alimentador_m=dato(Positivo, metros), con_neutro=dato(bool, True))


def circuito(id_="C1", w=1800.0, volts=120, neutro=None, fase="A", tab="T1", continua=False, metros=10.0, uso=None):
    return Circuito(id=id_, tablero_id=tab, descripcion=id_, carga_w=dato(Positivo, w), volts=volts, uso=uso, longitud_m=dato(Positivo, metros),
                    fases=["A", "B"] if volts == 240 else [fase], con_neutro=dato(bool, volts == 120 if neutro is None else neutro),
                    continua=dato(bool, continua))


def uno(c, **k):
    return valores(calcular(servicio(), condiciones(**k), [tablero()], [c])[0].circuitos["C1"])


def valores(r):
    return {k: v.valor if v else None for k, v in r}


def principal(*circuitos, **k):
    return valores(calcular(servicio(), condiciones(**k), [tablero()], list(circuitos))[0].tableros["T1"])


def test_tablas_coherentes():
    """Un error de digitación rompe el orden o la física: resistencia por área es casi constante en el cobre."""
    r = reglas.cargar()
    amp, res = r.valor("ampacidad-cobre", "calibres"), r.valor("resistencia-cobre", "calibres")
    amp_al, res_al = r.valor("ampacidad-aluminio", "calibres"), r.valor("resistencia-aluminio", "calibres")
    areas, tubos = r.valor("llenado-tubo", "conductores"), r.valor("llenado-tubo", "tubos")
    assert list(amp) == list(res) == list(areas["THHN"]) == list(areas["XHHW"]) and list(amp_al) == list(res_al) == list(amp)[1:]
    assert all(res_al[c][1] == res[c][1] and max(amp_al[c]) < max(amp[c]) and 1.6 < res_al[c][0] / res[c][0] < 1.7 for c in amp_al)
    for tabla in (list(amp.values()), list(amp_al.values()), *([[a] for a in f.values()] for f in areas.values()), [[v[1]] for v in res.values()], *([[x] for x in t.values()] for t in tubos.values())):
        for a, b in zip(tabla, tabla[1:]):
            assert all(x < y for x, y in zip(a, b))
    assert all(f == sorted(f) and len(set(f)) == 3 for f in amp.values())
    for calibre, (ohm, cmil) in res.items():
        assert ohm * cmil / 1000 == pytest.approx(12.9, rel=0.01), calibre
        if "/" not in calibre and int(calibre) < 100:  # definición de los calibres AWG
            assert cmil == pytest.approx((5 * 92 ** ((36 - int(calibre)) / 39)) ** 2, rel=0.01), calibre


def test_todo_en_borrador_nunca_aprueba():
    res, val = calcular(servicio(10000), condiciones(), [tablero(metros=5)], [circuito()])
    todos = [v for x in (*res.tableros.values(), *res.circuitos.values()) for _, v in x if v]
    assert all(v.estado == "revisar" and "Reglas sin aprobar" in v.motivo for v in todos)
    assert val and all(v.resultado == "revisar" for v in val)


def aprobadas(menos=()):
    r = reglas.cargar()
    return reglas.Reglas({k: x if k in menos else x.model_copy(update={"estado": "aprobada"}) for k, x in r.por_id.items()})


def test_solo_se_aprueba_con_reglas_y_datos_firmes():
    todos = lambda r: [v for x in (*r.tableros.values(), *r.circuitos.values()) for _, v in x if v]  # noqa: E731
    args = servicio(10000), condiciones(), [tablero(metros=5)], [circuito()]
    res, val = calcular(*args, aprobadas())
    assert {v.estado for v in todos(res)} == {"aprobado"}
    assert {v.regla_id: v.resultado for v in val} == {"circuitos-minimos": "no_cumple", "falla-tierra": "revisar", "falla-arco": "revisar", "caida-tension": "cumple"}
    # Una sola regla en borrador arrastra lo que depende de ella.
    res, _ = calcular(*args, aprobadas(menos=["protecciones-normalizadas"]))
    c = res.circuitos["C1"]
    assert c.corriente_a.estado == "aprobado"
    assert {x.estado for x in (c.interruptor_a, c.calibre_fase, c.calibre_tierra, c.tubo, c.caida_pct)} == {"revisar"}
    # Un supuesto también.
    supuesto = condiciones().model_copy(update={"aislamiento": dato(str, "THHN", "propuesto")})
    c = calcular(args[0], supuesto, *args[2:], aprobadas())[0].circuitos["C1"]
    assert c.interruptor_a.estado == "aprobado" and c.calibre_fase.estado == "revisar" and "Datos sin confirmar" in c.calibre_fase.motivo


@pytest.mark.parametrize("w,volts,continua,esperado", [
    (1800, 120, False, (15.0, 15, "14")), (1920, 120, False, (16.0, 20, "12")), (1920, 120, True, (16.0, 20, "12")),
    (4500, 240, True, (18.75, 25, "10")), (8000, 240, False, (33.33, 40, "8")), (12000, 240, False, (50.0, 50, "6")),
    (24000, 240, False, (100.0, 100, "1")), (26400, 240, False, (110.0, 110, "2")), (36000, 240, False, (150.0, 150, "1/0"))])
def test_ramales(w, volts, continua, esperado):
    """100 A usa la columna de 60 °C y por eso pide más cobre que 110 A con la de 75 °C."""
    r = uno(circuito(w=float(w), volts=volts, continua=continua, metros=1.0))
    assert (r["corriente_a"], r["interruptor_a"], r["calibre_fase"]) == esperado


def test_caida_a_mano():
    # 12 AWG: 1,98 ohm/kft = 6,496 ohm/km. 2 x 16 A x 6,496 x 0,020 km = 4,157 V; sobre 120 V, 3,46 %.
    r = uno(circuito(w=1920.0, metros=20.0), caida_maxima_pct=5.0)
    assert (r["calibre_fase"], r["fase_aumentada"]) == ("12", False) and r["caida_pct"] == pytest.approx(3.46, abs=0.01)
    r = uno(circuito(w=1920.0, metros=20.0), caida_maxima_pct=3.0)
    assert (r["calibre_fase"], r["calibre_neutro"], r["calibre_tierra"], r["fase_aumentada"]) == ("10", "10", "10", True)


def test_tierra_crece_en_proporcion():
    # 60 A con 4 AWG (60 °C: 6 AWG soporta 55 A). A 1/0 crece 105600/41740 = 2,53 veces: 10380 x 2,53 = 26261 cmil, pasa por poco de 6 AWG.
    m = Motor(servicio(), condiciones())
    assert m.calibre(m.ramal, 60, 60) == "4"
    assert [m.tierra(m.ramal, 60, "4", x) for x in ("4", "2", "1/0")] == ["10", "8", "4"]
    assert m.tierra(m.ramal, 20, "12", "8") == "8", "nunca mayor que la fase"


def test_temperatura_y_aislamiento():
    # 50 A: 6 AWG THHN a 45 °C soporta 75 x 0,87 = 65. TW a 45 °C baja a 55 x 0,71 = 39 y no alcanza.
    assert uno(circuito(w=12000.0, volts=240, metros=1.0), temperatura_ambiente_c=45.0)["calibre_fase"] == "6"
    assert uno(circuito(w=12000.0, volts=240, metros=1.0), temperatura_ambiente_c=45.0, aislamiento="TW")["calibre_fase"] == "3"
    assert uno(circuito(), temperatura_ambiente_c=60.0)["calibre_fase"] is None


def test_neutro_conductores_y_tubo():
    con, sin = (uno(circuito(w=4500.0, volts=240, neutro=x)) for x in (True, False))
    assert (con["conductores_totales"], sin["conductores_totales"]) == (4, 3)
    assert (con["calibre_neutro"], sin["calibre_neutro"]) == ("12", "no lleva")
    # 3 de 6 AWG y 1 de 10: 0,1732 pulg2. PVC de 3/4 admite 0,2032; EMT de 1/2 admite 0,1216.
    r = uno(circuito(w=12000.0, volts=240, neutro=True, metros=1.0))
    assert (r["calibre_tierra"], r["tubo"]) == ("10", '3/4"')
    assert uno(circuito(), canalizacion="ENT")["tubo"] is None


def test_proteccion_de_aires_y_motores():
    """La mayor sin pasar de 1,75 veces la corriente, como el minisplit de los ejemplos, y nunca un interruptor que no se consigue."""
    def protege(w, uso="climatizacion"):
        r = calcular(servicio(), condiciones(), [tablero()], [circuito(w=w, volts=240, uso=uso)])[0].circuitos["C1"]
        return r.interruptor_a.valor, r.calibre_fase.valor
    assert protege(1100.0) == (20, "12") and protege(4800.0, "motor") == (30, "10")
    assert protege(24_000.0)[0] == 175
    assert 35 not in reglas.cargar().valor("protecciones-normalizadas", "valores")


def test_calentador_sin_definir():
    """Queda listo para uno instantáneo. Si se dijo cuál es, manda su placa."""
    c = circuito(w=6000.0, volts=240, uso="calentador")
    dicho = c.model_copy(update={"equipo_id": "e1"})
    a, b = (calcular(servicio(), condiciones(), [tablero()], [x])[0].circuitos["C1"] for x in (c, dicho))
    assert (a.interruptor_a.valor, a.calibre_fase.valor) == (50, "6") and b.interruptor_a.valor < 50


def test_lo_que_falta_no_se_inventa():
    r = calcular(servicio(), condiciones(material_conductor="plata"), [tablero()], [circuito()])[0].circuitos["C1"]
    assert r.interruptor_a.valor == 15 and r.calibre_fase.valor is None and "plata" in r.calibre_fase.motivo
    assert set(valores(calcular(servicio(), condiciones(), [tablero()], [circuito(w=None)])[0].circuitos["C1"]).values()) == {None, 3}
    t = calcular(servicio(), condiciones(), [tablero()], [circuito(), circuito("C2", w=None)])[0].tableros["T1"]
    assert t.demanda_w.valor is None and "C2" in t.demanda_w.motivo and t.interruptor_a.valor is None
    r = calcular(servicio(), condiciones(), [tablero()], [circuito(w=3000.0, volts=240, uso="climatizacion")])[0].circuitos["C1"]
    assert (r.interruptor_a.valor, r.calibre_fase.valor) == (20, "12")
    assert calcular(servicio(), condiciones(), [tablero()], [circuito(w=99000.0, volts=240)])[0].circuitos["C1"].interruptor_a.valor is None


@pytest.mark.parametrize("w,esperado", [(83, (100, "4")), (125, (125, "2")), (150, (150, "1")), (175, (175, "1/0")), (200, (200, "2/0")),
                                        (225, (225, "3/0")), (300, (300, "250")), (350, (350, "350")), (400, (400, "400"))])
def test_acometida(w, esperado):
    """Coincide con la tabla publicada de acometidas de vivienda en cobre."""
    r = principal(circuito(w=w * 240.0, volts=240))
    assert (r["interruptor_a"], r["calibre_fase"]) == esperado


def test_acometida_de_aluminio():
    """100 A en aluminio: 2 AWG con la reducción de vivienda y 6 AWG de tierra. 200 A: 4/0. Los circuitos siguen en cobre."""
    k = {"material_acometida": "aluminio", "aislamiento_acometida": "XHHW-2"}
    for w, esperado in ((83, (100, "2", "8")), (200, (200, "4/0", "4"))):
        r = principal(circuito(w=w * 240.0, volts=240), **k)
        assert (r["interruptor_a"], r["calibre_fase"], r["calibre_tierra"]) == esperado
    assert uno(circuito(uso="general"), **k)["calibre_fase"] == "12"
    m = Motor(servicio(), condiciones(**k))
    assert m.tierra(m.acometida, 100, "2", "2") == "6" and m.caida(m.acometida, "2", 80, 30, 240) > m.caida(m.ramal, "2", 80, 30, 240)
    assert m.tubo(m.acometida, ["2", "2", "2", "6"])[0] == '1 1/4"', "32 mm, el tubo que se usa en obra"


def test_criterio_de_ramales():
    """Una luz de 100 VA lleva 20 A y 12 AWG por costumbre, aunque la norma permita 15 A y 14. Sin uso conocido no se aplica."""
    for uso in ("iluminacion", "general", "humo"):
        r = uno(circuito(w=100.0, uso=uso))
        assert (r["interruptor_a"], r["calibre_fase"], r["calibre_tierra"]) == (20, "12", "12")
    assert (uno(circuito(w=100.0))["interruptor_a"], uno(circuito(w=100.0))["calibre_fase"]) == (15, "14")


def test_detectores_solo_en_apartamentos():
    p = proyecto()
    assert not any(c.uso == "humo" for c in base.circuitos_base(p).circuitos)
    p = p.model_copy(update={"requisitos": p.requisitos.model_copy(update={"tipo_vivienda": "apartamento"})})
    assert [c.carga_w.valor for c in base.circuitos_base(p).circuitos if c.uso == "humo"] == [100]


def test_demanda_a_mano():
    """186 m2: 6138 VA de luces, 3000 de cocina y 1500 de lavandería = 10638 VA. 3000 + 35 % de 7638 = 5673."""
    c = [circuito("G", 6138.0, uso="general"), circuito("K1", 1500.0, uso="tomas-cocina", fase="B"), circuito("K2", 1500.0, uso="tomas-cocina", fase="B"),
         circuito("L", 1500.0, uso="lavanderia", fase="B"), circuito("B", None, uso="bano")]
    assert principal(*c)["demanda_w"] == pytest.approx(5673.3, abs=0.1)
    c += [circuito("R", 12000.0, 240, uso="cocina"), circuito("S", 4000.0, 240, uso="secadora"), circuito("W", 4500.0, 240, uso="calentador")]
    assert principal(*c)["demanda_w"] == pytest.approx(5673.3 + 8000 + 5000 + 4500, abs=0.1)
    c += [circuito(f"F{i}", 1000.0, uso="fijo") for i in range(3)]  # cuatro fijos con el calentador: 75 %
    assert principal(*c)["demanda_w"] == pytest.approx(5673.3 + 13000 + 0.75 * 7500, abs=0.1)
    c += [circuito("AC", 3000.0, 240, uso="climatizacion"), circuito("BO", 800.0, uso="motor")]  # solo el mayor lleva 25 % más
    assert principal(*c)["demanda_w"] == pytest.approx(5673.3 + 13000 + 5625 + 3750 + 800, abs=0.1)


@pytest.mark.parametrize("kw,demanda", [(1.5, 1500), (6, 4800), (10, 8000), (12, 8000), (12.4, 8000), (12.5, 8400), (16, 9600)])
def test_demanda_de_cocina(kw, demanda):
    assert principal(circuito(w=kw * 1000, volts=240, uso="cocina"))["demanda_w"] == demanda


def test_manda_la_fase_mas_cargada_y_cuentan_los_subtableros():
    t = [tablero(), tablero("T2", "T1", 20.0)]
    c = [circuito("C1", 1200.0), circuito("C2", 1800.0, fase="B", tab="T2"), circuito("C3", 1800.0), circuito("C4", 4500.0, 240, tab="T2")]
    r = {k: valores(v) for k, v in calcular(servicio(), condiciones(), t, c)[0].tableros.items()}
    assert (r["T1"]["demanda_w"], r["T1"]["corriente_a"], r["T1"]["interruptor_a"]) == (9300, 43.8, 100)
    assert (r["T2"]["demanda_w"], r["T2"]["corriente_a"], r["T2"]["interruptor_a"]) == (6300, 33.8, 60), "el mínimo de un alimentador"
    assert r["T1"]["calibre_tierra"] == "8" and r["T2"]["calibre_tierra"] == "10" and r["T2"]["supresor_sobretensiones"] is None


# --- Cuadro inicial ---

def proyecto(equipos=(), lado=9.0, conds=None):
    from electricos.flujo.revisiones import campos_nuevos
    pr = Procedencia(origen="ingeniero", confianza=None, metodo="prueba")
    def cuarto(id_, x, ancho, tipo, fuera=False):
        return Recinto(id=id_, nivel_id="N1", procedencia=pr, tipo=dato(str, tipo), exterior=dato(bool, fuera),
                       poligono=[(x, 0.0), (x + ancho, 0.0), (x + ancho, lado), (x, lado)])
    p = campos_nuevos("p1")
    r = p["requisitos"]
    p |= {"archivos": [Archivo(id="a1", rol="arquitectonico", formato="dxf", sha256="0" * 64)],
          "niveles": [Nivel(id="N1", archivo_id="a1", nombre="Planta 1", espacio="model", region=None, metros_por_unidad=dato(Positivo, 1.0),
                            origen_archivo=(0.0, 0.0), rotacion_grados=0.0)],
          "recintos": [cuarto("r1", 0.0, 4.0, "sala"), cuarto("r2", 4.15, 4.0, "cocina"), cuarto("r3", 8.3, 3.0, "cochera"), cuarto("r4", 20.0, 3.0, "patio", True)],
          "requisitos": r.model_copy(update={"equipos": list(equipos), **({"condiciones": conds} if conds else {})})}
    return Proyecto(**p)


def equipo(tipo, w=None, volts=None, neutro=None):
    return Equipo(id=tipo, tipo=tipo, recinto_id=None, carga_w=dato(Positivo, w), volts=dato(Tension, volts), con_neutro=dato(bool, neutro))


def test_cuadro_inicial_sin_ningun_dato():
    b = base.circuitos_base(proyecto())
    # Por fuera de los muros: (4 + 0,15 + 4 + 0,30) x (9 + 0,30). La cochera y el patio no cuentan.
    assert b.area_m2 == pytest.approx(8.45 * 9.3, rel=0.001)
    assert [c.uso for c in b.circuitos] == ["iluminacion"] * 2 + ["general"] * 2 + ["tomas-cocina"] * 3 + ["lavanderia", "bano", "cocina", "calentador", "exteriores"] + ["prevista"] * 2
    assert sum(c.carga_w.valor for c in b.circuitos if c.uso in ("general", "iluminacion")) == pytest.approx(33 * b.area_m2, abs=0.2)
    assert len(b.supuestos) == 6 and all(d.estado != "confirmado" for c in b.circuitos for d in (c.carga_w, c.longitud_m, c.continua))
    res, val = calcular(servicio(), b.condiciones, b.tableros, b.circuitos)
    assert res.tableros["T1"].interruptor_a.valor == 100
    assert all(res.circuitos[c.id].interruptor_a.valor >= 20 for c in b.circuitos if c.uso in ("tomas-cocina", "bano", "lavanderia"))
    assert next(v for v in val if v.regla_id == "circuitos-minimos").motivo == "Están todos los circuitos mínimos"
    a, bb = (sum(c.carga_w.valor or 0 for c in b.circuitos if c.fases == [f]) for f in "AB")
    assert abs(a - bb) <= 1500


def test_cuadro_con_equipos():
    b = base.circuitos_base(proyecto([equipo("cocina", 10000.0, 240, True), equipo("ducha-electrica", 5500.0, 240, False), equipo("lavadora", 500.0, 120, True),
                                      equipo("refrigeradora", 600.0, 120, True), equipo("aire-acondicionado", 2000.0, 240, False), equipo("porton")]))
    c = {x.descripcion: x for x in b.circuitos}
    assert (c["Cocina eléctrica"].carga_w.valor, c["Cocina eléctrica"].carga_w.estado) == (10000, "confirmado")
    assert (c["Calentador de agua"].carga_w.valor, c["Calentador de agua"].carga_w.estado) == (6000, "propuesto"), "el mínimo del reglamento supera la placa"
    assert c["Refrigeradora"].uso == "incluida" and c["Aire acondicionado"].uso == "climatizacion"
    assert "Lavadora" not in c and sum(x.uso == "calentador" for x in b.circuitos) == 1
    assert b.avisos == [{"codigo": "sin-tension", "equipo": "porton"}]


def test_respeta_las_condiciones_de_la_persona():
    b = base.circuitos_base(proyecto(conds=condiciones(canalizacion="EMT", factor_potencia=None)))
    assert b.supuestos == ["factor_potencia"] and b.condiciones.canalizacion.valor == "EMT"
    vacio = proyecto()
    b = base.circuitos_base(vacio.model_copy(update={"recintos": []}))
    assert b.circuitos == [] and b.avisos[0]["codigo"] == "sin-area"
    assert math.isclose(b.area_m2, 0)
