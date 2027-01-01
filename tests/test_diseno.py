"""La instalación: qué se propone, qué se corrige, qué se dibuja y qué se aprende."""
import io
import json
import math
import re
from collections import Counter
from types import SimpleNamespace

import ezdxf
import pytest
from ezdxf import bbox
from shapely import Point, Polygon
from test_recintos import aprobar, cambios, leido, planta_dxf, procesar  # noqa: F401
from test_requisitos import datos, equipo, listo  # noqa: F401
from test_servidor import CLAVE, anonimo, cfg, crear, filas, subir, web  # noqa: F401

from electricos.calc.base import area_por_planta, con_supuestos
from electricos.calc.reglas import cargar
from electricos.cli import main
from electricos.diseno import cajetin, cuadros, detalles, paredes, telecom
from electricos.diseno.asentar import CIELO, asentar, espacios, rutas, TABLERO
from electricos.diseno.control import control, letra
from electricos.diseno.rotulos import Ocupado, alrededor, arco
from electricos.diseno.catalogo import catalogo, clase
from electricos.diseno.criterios import Casa, Criterios, _votos
from electricos.diseno.cuadros import REVISAR
from electricos.diseno.lienzo import espacio_libre
from electricos.diseno.copia import copiar, piezas_de
from electricos.diseno.plano import agregar_electrico, escribir_electrico
from electricos.diseno.propuesta import comparar, proponer
from electricos.diseno.revisar import revisar
from electricos.extract.control import MARCA
from electricos.extract.extraccion import reconocer
from electricos.flujo import base, revisiones
from electricos.modelo import Abertura, Archivo, Dato, Equipo, Mueble, Positivo, Procedencia, Proyecto, Tension


def campos_de_plano(ruta):
    e, campos = reconocer(ezdxf.readfile(ruta), "arq"), revisiones.campos_nuevos("casa")
    campos.update(archivos=[Archivo(id="arq", rol="arquitectonico", formato="dxf", sha256="0" * 64)],
                  **{k: getattr(e, k) for k in ("niveles", "recintos", "aberturas", "muebles")})
    return campos


@pytest.fixture(scope="module", params=[0, 1], ids=["casa_2_recamaras", "casa_cochera_terraza"])
def casa(request, tmp_path_factory):
    """Las dos plantas sintéticas, con su propuesta."""
    from conftest import PLANTAS, generar_planta
    ruta = generar_planta(PLANTAS[request.param], tmp_path_factory.mktemp("plantas"))[1]
    return ruta, Proyecto(**proponer(campos_de_plano(ruta)))


# --- Paredes ---

def abertura(tipo, a, b):
    return Abertura(id=f"{tipo}{a[0]:.0f}", nivel_id="N1", tipo=tipo, extremos=(a, b), recintos=[], bisagra=None,
                    procedencia=Procedencia(origen="detectado", confianza=None, metodo="prueba"))


def test_paredes_cortadas_por_puertas():
    w = paredes.Pared(Polygon([(0, 0), (4, 0), (4, 3), (0, 3)]), [
        abertura("puerta", (1, -0.07), (2, -0.07)), abertura("ventana", (4.07, 1), (4.07, 2)), abertura("puerta", (1, 5), (2, 5)), abertura("vano", (4.07, 3.1), (4.07, 3.9))])
    assert [(h.desde, h.hasta) for h in w.huecos] == [(1, 2), (5, 6)], "solo cuentan las que están en sus paredes"
    [(a, b)] = w.tramos()
    assert (a, b) == (2, 15), "la pared sigue por las esquinas y da la vuelta"
    lugares = w.repartir((a, b), 1.8)
    assert paredes.hueco_maximo(lugares, (a, b)) <= 1.8 and len(lugares) == 4
    for s in lugares:
        (x, y), giro = w.punto(s)
        dentro = x - math.sin(math.radians(giro)) * 0.1, y + math.cos(math.radians(giro)) * 0.1
        assert Polygon([(0, 0), (4, 0), (4, 3), (0, 3)]).contains(Point(dentro)), "el símbolo mira hacia el cuarto"
    assert paredes.hueco_maximo([], (0, 3)) == math.inf


# --- Propuesta ---

def test_casa_de_dos_plantas(tmp_path):
    """La planta alta está dibujada primero: igual el tablero va abajo y cada planta tiene su circuito de luces."""
    import sinteticos
    from conftest import PLANTAS, generar_planta
    doc = sinteticos.dos_plantas(ezdxf.readfile(generar_planta(PLANTAS[0], tmp_path)[1]))
    for x, titulo in ((2, "PLANTA ALTA"), (102, "PLANTA BAJA")):
        doc.modelspace().add_text(titulo, height=0.3).set_placement((x, -1))
    doc.saveas(tmp_path / "dos.dxf")
    p = Proyecto(**proponer(campos_de_plano(tmp_path / "dos.dxf")))
    baja, alta = p.niveles
    assert (baja.nombre, alta.nombre) == ("Planta baja", "Planta alta") and p.tableros[0].nivel_id == baja.id
    piso = {d.id: d.nivel_id for d in p.dispositivos}
    for uso in ("iluminacion", "general", "bano"):
        for c in (c for c in p.circuitos if c.uso == uso):
            assert len({piso[d.id] for d in p.dispositivos if d.circuito_id == c.id}) == 1, f"{c.descripcion} no cruza de planta"
    luces = [c for c in p.circuitos if c.uso == "iluminacion"]
    areas = area_por_planta(p)
    assert len(luces) == sum(math.ceil(a / 60) for a in areas.values()) and sum(c.uso == "bano" for c in p.circuitos) == 2
    assert {d.nivel_id for d in p.dispositivos if d.tipo == "toma-exterior"} >= {baja.id}
    assert [h for h in revisar(p) if h["bloquea"] or h["regla"] and h["cumple"] is False] == []


@pytest.fixture(scope="module")
def con_dos(tmp_path_factory):
    """Dos plantas de más de 60 m²: la alta lleva su tablero."""
    import sinteticos
    from conftest import PLANTAS, generar_planta
    d = tmp_path_factory.mktemp("dos")
    doc = sinteticos.dos_plantas(ezdxf.readfile(generar_planta(PLANTAS[-1], d)[1]))
    for x, titulo in ((2, "PLANTA BAJA"), (102, "PLANTA ALTA")):
        doc.modelspace().add_text(titulo, height=0.3).set_placement((x, -1))
    doc.saveas(ruta := d / "dos.dxf")
    p = Proyecto(**proponer(campos_de_plano(ruta)))
    assert area_por_planta(p)[p.niveles[1].id] >= 60
    return ruta, p


def test_tablero_en_la_planta_alta(con_dos):
    _, p = con_dos
    t1, t2 = p.tableros
    baja, alta = p.niveles
    assert (t1.nivel_id, t2.nivel_id, t2.alimentado_por) == (baja.id, alta.id, "T1") and t2.longitud_alimentador_m.valor >= 3
    de = {c.id: c.tablero_id for c in p.circuitos}
    for d in p.dispositivos:
        c = next((c for c in p.circuitos if c.id == d.circuito_id), None)
        if c and c.uso in ("iluminacion", "general", "bano"):
            assert de[c.id] == (t1 if d.nivel_id == baja.id else t2).id
    r1, r2 = (p.resultados.tableros[t.id] for t in p.tableros)
    assert r1.demanda_w.valor > r2.demanda_w.valor and r2.interruptor_a.valor == 60 and r2.interruptor_a.estado == "revisar"
    usados = [i for c in p.circuitos if c.tablero_id == "T1" for i in c.posiciones] + [i for v in espacios(p, t1).values() for i in v]
    assert len(usados) == len(set(usados)) and espacios(p, t1) == {"T2": [1, 3]}
    # Guardar sin cambios no cambia nada, y quitar el segundo tablero devuelve todo al principal.
    campos = {k: getattr(p, k) for k in Proyecto.model_fields}
    assert Proyecto(**asentar(dict(campos))) == p
    uno = asentar({**campos, "tableros": [t1]})
    assert len(uno["tableros"]) == 1 and {c.tablero_id for c in uno["circuitos"]} == {"T1"} and {c.id for c in uno["circuitos"]} == de.keys()
    solo = proponer(dict(campos), Criterios(un_tablero=True))
    assert len(solo["tableros"]) == 1
    # Quitarlo cuenta como una costumbre; dejarlo, no.
    assert _votos(Casa("a", p, Proyecto(**uno)))["tableros"] == (True, True) and _votos(Casa("b", p, p))["tableros"][0] is False


def test_dos_tableros_en_el_plano(con_dos, tmp_path):
    ruta, p = con_dos
    escribir_electrico(ruta, p, "arq", tmp_path / "e.dxf")
    doc = ezdxf.readfile(tmp_path / "e.dxf")
    textos = [x.dxf.text for x in doc.modelspace().query("TEXT")]
    assert not doc.audit().errors and {"VA A TB", "VIENE DE TA", "VIENE DEL TABLERO TA", "TABLERO TA", "TABLERO TB"} <= set(textos)
    assert not [t for t in textos if re.search(r"\bT\d", t)], "por dentro son T1 y T2, pero así no se escriben"
    condiciones, _ = con_supuestos(p.requisitos.condiciones)
    filas = [f for t in p.tableros for f in cuadros.de_circuitos(p, condiciones, t)]
    assert len(filas) == len(p.circuitos) + 1 and all(set(f) - {""} <= set(textos) for f in filas)
    for c in p.circuitos:
        assert sum(s.startswith(f"{c.id}  ") for s in textos) == 1, "una vez en el unifilar"


def test_un_criterio_nuevo_no_agrega_circuitos_a_lo_guardado(casa):
    """Una casa grande diseñada antes tenía un solo circuito de luces: al guardarla no le aparece uno vacío."""
    _, p = casa
    campos = {k: getattr(p, k) for k in Proyecto.model_fields}
    luces = [c.id for c in p.circuitos if c.uso == "iluminacion"]
    campos["circuitos"] = [c for c in p.circuitos if c.id not in luces[1:]]
    campos["dispositivos"] = [d.model_copy(update={"circuito_id": luces[0]}) if d.circuito_id in luces else d for d in p.dispositivos]
    n = asentar(campos)
    assert sum(c.uso == "iluminacion" for c in n["circuitos"]) == 1 and not [h for h in revisar(SimpleNamespace(**n)) if h["bloquea"]]


def test_propuesta_sin_pendientes(casa):
    _, p = casa
    malos = [h for h in revisar(p) if h["bloquea"] or h["regla"] and h["cumple"] is False]
    assert malos == []
    recintos = {r.id: r for r in p.recintos}
    for d in p.dispositivos:
        assert d.procedencia.origen == "propuesto"
        if d.recinto_id and not recintos[d.recinto_id].exterior.valor:
            assert Polygon(recintos[d.recinto_id].poligono).buffer(0.01).contains(Point(d.posicion))
    for a in p.aberturas:
        if a.tipo != "ventana":
            (x0, y0), (x1, y1) = a.extremos
            medio = Point((x0 + x1) / 2, (y0 + y1) / 2)
            assert all(medio.distance(Point(d.posicion)) > 0.3 for d in p.dispositivos if catalogo().tipos[d.tipo].muro), "nada en el paso"
    for i, a in enumerate(p.dispositivos):
        cerca = [b for b in p.dispositivos[i + 1:] if b.recinto_id == a.recinto_id and math.dist(a.posicion, b.posicion) <= 0.15]
        assert not cerca, a.id


def test_propuesta_determinista(casa):
    ruta, p = casa
    assert Proyecto(**proponer(campos_de_plano(ruta))) == p


def test_circuitos_y_protecciones(casa):
    _, p = casa
    tipos, circuitos = {r.id: r.tipo.valor for r in p.recintos}, {c.id: c for c in p.circuitos}
    for d in p.dispositivos:
        lugar, c = tipos.get(d.recinto_id), circuitos.get(d.circuito_id)
        if clase(d.tipo) == "toma":
            gfci = p.resultados.dispositivos[d.id].falla_tierra
            assert gfci.estado == "revisar", "la regla está en borrador"
            if lugar in ("bano", "cuarto-pilas", "cochera", None):
                assert gfci.valor is True
            if lugar == "dormitorio":
                assert gfci.valor is False
            if lugar == "bano":
                assert c.uso == "bano"
            if lugar == "cocina" and d.tipo != "toma-240":
                assert c.uso == "tomas-cocina"
    afci = {c.uso: p.resultados.circuitos[c.id].falla_arco.valor for c in p.circuitos}
    assert afci["general"] and afci["tomas-cocina"] and not afci["bano"] and not afci["cocina"]
    assert {v.regla_id for v in p.validaciones} >= {"falla-tierra", "falla-arco", "tomas-paredes", "iluminacion-minima", "ubicacion-tablero"}
    assert all(v.resultado == "revisar" for v in p.validaciones)


def test_longitudes_y_posiciones(casa):
    _, p = casa
    [t] = p.tableros
    lugar, usados = {d.id: d for d in p.dispositivos}, []
    for c in p.circuitos:
        tramos = rutas(p)[c.id]
        assert {h for _, h, _ in tramos} == {d.id for d in p.dispositivos if d.circuito_id == c.id and clase(d.tipo) != "apagador"}
        # Nunca menos que ir recto a la salida más lejana, ni más que recorrerlas todas dos veces.
        rectas = [abs(lugar[h].posicion[0] - t.posicion[0]) + abs(lugar[h].posicion[1] - t.posicion[1]) for _, h, _ in tramos]
        assert max(rectas) <= c.longitud_m.valor + 0.1 and c.longitud_m.valor <= 2 * sum(rectas) + 2 * CIELO
        assert c.longitud_m.estado == "propuesto"
        usados += c.posiciones
        for i, f in zip(c.posiciones, c.fases if c.volts == 120 else []):
            assert "AB"[(i - 1) // 2 % 2] == f
        if c.volts == 240:
            a, b = c.posiciones
            assert b == a + 2
        if c.uso not in ("bano", "prevista"):
            assert p.resultados.circuitos[c.id].caida_pct.valor <= 3
    assert len(usados) == len(set(usados))
    assert t.longitud_alimentador_m.valor == 40 and "supuesta" in t.longitud_alimentador_m.origen, "sin medidor se dice que es un supuesto"
    assert 0 < p.resultados.tableros["T1"].caida_pct.valor <= 3


def test_cocina_abierta_a_la_sala(casa):
    """Sin un cuarto que sea solo la cocina, se usa el ambiente donde está el mueble, aunque la pared sea corta."""
    campos = revisiones.campos_de(casa[1])
    cuartos = [r.model_copy(update={"tipo": r.tipo.model_copy(update={"valor": "sala-comedor"})}) if r.tipo.valor == "cocina" else r for r in campos["recintos"]]
    cocina = next(r.id for r in campos["recintos"] if r.tipo.valor == "cocina")
    p = Proyecto(**proponer({**campos, "recintos": cuartos}))
    for c in p.circuitos:
        if c.uso in ("tomas-cocina", "cocina"):
            assert cocina in {d.recinto_id for d in p.dispositivos if d.circuito_id == c.id}, c.descripcion
    assert not [h for h in revisar(p) if h["bloquea"]]


@pytest.mark.parametrize("visto", [True, False])
def test_el_bano_se_sirve_en_el_lavatorio(casa, visto):
    """El tomacorriente y una luz van en el lavatorio y nunca en la ducha, se vea o no el lavatorio en el plano."""
    campos = revisiones.campos_de(casa[1])
    bano = next(r for r in campos["recintos"] if r.tipo.valor == "bano")
    w = paredes.Pared(Polygon(bano.poligono), [a for a in campos["aberturas"] if a.nivel_id == bano.nivel_id])
    puerta = next(h for h in w.huecos if h.abertura.tipo != "ventana")
    lejos = max((w.punto(s / 10)[0] for s in range(int(w.largo * 10))), key=lambda q: math.dist(q, puerta.abertura.extremos[0]))
    base = next(iter(campos["muebles"]), None) or Mueble(id="m0", nivel_id=bano.nivel_id, recinto_id=bano.id, tipo="ducha", posicion=lejos, rotacion_grados=0,
                                                         procedencia=Procedencia(origen="detectado", confianza=0.7, metodo="forma dibujada", handles=["0"]))
    lavatorio = w.punto(puerta.hasta + 0.5)[0]
    otros = [m for m in campos["muebles"] if m.recinto_id != bano.id]
    otros += [base.model_copy(update={"id": f"m-{t}", "nivel_id": bano.nivel_id, "recinto_id": bano.id, "tipo": t, "posicion": q})
              for t, q in (("ducha", lejos), ("lavatorio", lavatorio))[:1 + visto]]
    p = Proyecto(**proponer({**campos, "muebles": otros}))
    suyos = [d for d in p.dispositivos if d.recinto_id == bano.id]
    tomas, luces = ([d.posicion for d in suyos if clase(d.tipo) == k] for k in ("toma", "luz"))
    assert tomas and all(math.dist(q, lejos) >= 0.9 for q in tomas)
    assert any(d.tipo == "luz-pared" for d in suyos)
    codigos = {h["codigo"] for h in revisar(p)}
    assert ("sin-lavatorio" in codigos) != visto or any(r.tipo.valor == "bano" and r.id != bano.id for r in p.recintos)
    if visto:
        assert min(math.dist(q, lavatorio) for q in tomas) <= 0.9 and min(math.dist(q, lavatorio) for q in luces) <= 0.5
    d = next(d for d in suyos if clase(d.tipo) == "toma")
    mal = p.model_copy(update={"dispositivos": [x.model_copy(update={"posicion": lejos}) if x.id == d.id else x for x in p.dispositivos]})
    assert "toma-en-ducha" in {h["codigo"] for h in revisar(mal)}


def test_la_cocina_lleva_su_salida_detras(casa):
    _, p = casa
    for m in (m for m in p.muebles if m.tipo == "cocina"):
        assert any(d.tipo == "toma-240" and math.dist(d.posicion, m.posicion) < 0.8 for d in p.dispositivos)
        assert all(math.dist(d.posicion, m.posicion) >= 0.4 for d in p.dispositivos if d.procedencia.metodo == "tomas-encimera"), "nunca encima de la cocina"


def test_equipos_que_se_agregan_despues(casa):
    """Un equipo nuevo trae su circuito y su salida. Lo ya ubicado y los números de circuito no cambian."""
    _, p = casa

    def eq(id_, tipo, w, v, r=None):
        return Equipo(id=id_, tipo=tipo, recinto_id=r, carga_w=Dato[Positivo](valor=w, estado="confirmado", origen="x"),
                      volts=Dato[Tension](valor=v, estado="confirmado", origen="x"), con_neutro=Dato[bool](valor=False, estado="confirmado", origen="x"))
    from electricos.diseno.asentar import asentar
    cuarto = next(r.id for r in p.recintos if r.tipo.valor == "dormitorio")
    campos = revisiones.campos_de(p)
    nuevo = Proyecto(**asentar({**campos, "requisitos": p.requisitos.model_copy(update={"equipos": [
        eq("e1", "aire-acondicionado", 2000.0, 240, cuarto), eq("e2", "tanque-agua-caliente", 4500.0, 240)]})}))
    antes, ahora = {c.id: c.uso for c in p.circuitos}, {c.id: c for c in nuevo.circuitos}
    [fuera] = antes.keys() - ahora.keys()
    assert next(c for c in p.circuitos if c.id == fuera).equipo_id.startswith("prevista-aire"), "el aire que se compró toma el lugar de su prevista"
    assert {k: c.uso for k, c in ahora.items() if k in antes} == {k: v for k, v in antes.items() if k != fuera}
    [aire] = [c for c in nuevo.circuitos if c.equipo_id == "e1"]
    adentro, afuera = [d for d in nuevo.dispositivos if d.circuito_id == aire.id]
    assert (adentro.tipo, afuera.tipo, adentro.recinto_id) == ("evaporadora", "condensadora", cuarto)
    quedan = [d for d in p.dispositivos if d.circuito_id != fuera]
    assert nuevo.dispositivos[:len(quedan)] == quedan
    sin = Proyecto(**asentar(revisiones.campos_de(nuevo) | {"requisitos": p.requisitos}))
    assert [d.id for d in sin.dispositivos] == [d.id for d in quedan], "al quitar el equipo se va su salida"


def test_avisos_de_lo_que_se_rompe(casa):
    _, p = casa

    def codigos(**k):
        return {h["codigo"] for h in revisar(p.model_copy(update=k))}
    d = p.dispositivos
    assert "circuito-vacio" in codigos(dispositivos=[x for x in d if x.tipo != "toma-240"])
    assert "sin-circuito" in codigos(dispositivos=[d[0].model_copy(update={"circuito_id": None}), *d[1:]])
    assert {"pared-lejos", "sin-toma"} <= codigos(dispositivos=[x for x in d if clase(x.tipo) != "toma"])
    assert {"no-controla", "sin-luz"} <= codigos(dispositivos=[x.model_copy(update={"controla": []}) for x in d if clase(x.tipo) != "luz"])
    assert "sin-apagador" in codigos(dispositivos=[x for x in d if clase(x.tipo) != "apagador"])
    grande = next(c.id for c in p.circuitos if c.volts == 240)
    assert "otra-tension" in codigos(dispositivos=[d[0].model_copy(update={"circuito_id": grande}), *d[1:]])
    bano = next(r for r in p.recintos if r.tipo.valor == "bano")
    assert "tablero-prohibido" in codigos(tableros=[p.tableros[0].model_copy(update={"posicion": bano.poligono[0]})])


def test_comparar_dice_que_se_corrigio(casa):
    _, p = casa
    d = list(p.dispositivos)
    persona = Procedencia(origen="ingeniero", confianza=None, metodo="marcado en la web")
    x, y = d[0].posicion
    final = p.model_copy(update={"dispositivos": [
        d[0].model_copy(update={"posicion": (x, y + 1)}), d[1].model_copy(update={"tipo": "toma-alta"}), *d[3:],
        d[2].model_copy(update={"id": "nuevo", "procedencia": persona})]})
    r = comparar(p, final)
    assert {k: r[k] for k in ("sin_cambio", "movidos", "cambiados", "eliminados", "agregados")} == dict(
        sin_cambio=len(d) - 3, movidos=1, cambiados=1, eliminados=1, agregados=1)
    assert next(c for c in r["correcciones"] if c["accion"] == "movidos")["metros"] == 1.0
    assert comparar(p, p)["correcciones"] == []


# --- Plano ---

@pytest.fixture(scope="module")
def dibujado(casa, tmp_path_factory):
    ruta, p = casa
    antes = ruta.read_bytes()
    escribir_electrico(ruta, p, "arq", salida := tmp_path_factory.mktemp("electrico") / "e.dxf")
    assert ruta.read_bytes() == antes
    return ezdxf.readfile(ruta), ezdxf.readfile(salida), p


def es_titulo(x) -> bool:
    return x.dxftype() == "TEXT" and x.dxf.text.startswith("PLANTA DE DISTRIBUCIÓN")


def corrimiento(plano) -> float:
    """Cuánto a la derecha está la planta de tomacorrientes, según los títulos."""
    a, b = (next(x.dxf.insert.x for x in plano.modelspace() if es_titulo(x) and cual in x.dxf.text) for cual in ("ILUMINACIÓN", "TOMACORRIENTES"))
    return b - a


def test_luces_y_tomacorrientes_en_plantas_separadas(dibujado):
    """Cada una sobre su propia copia de la casa, sin nada de la otra."""
    original, plano, _ = dibujado
    dx, antes = corrimiento(plano), {x.dxf.handle for x in original.modelspace()}
    ancho = bbox.extents(original.modelspace(), fast=True).size.x
    limite = bbox.extents(original.modelspace(), fast=True).extmin.x + dx
    assert dx > ancho
    de = lambda *capas: [x for x in plano.modelspace() if x.dxf.layer in capas]  # noqa: E731
    simbologia = min(x.dxf.insert.x for x in plano.modelspace().query("TEXT") if x.dxf.text == "SIMBOLOGÍA")
    donde = lambda e: bbox.extents([e], fast=True).center.x  # noqa: E731
    luces = [x for x in de("E-LUCES", "E-APAGADORES", "E-CIRCUITOS-LUCES", "E-TEXTOS-LUCES") if donde(x) < simbologia]
    tomas = [x for x in de("E-TOMAS", "E-EQUIPOS", "E-TELECOM", "E-CIRCUITOS-TOMAS", "E-TEXTOS-TOMAS") if donde(x) < simbologia]
    assert luces and tomas and all(donde(x) < limite for x in luces) and all(donde(x) > limite for x in tomas)
    muros = [x for x in original.modelspace() if x.dxf.layer == "A-MUROS"]
    copias = [x for x in plano.modelspace() if x.dxf.layer == "A-MUROS" and x.dxf.handle not in antes]
    assert len(muros) == len(copias) > 0
    a, b = bbox.extents(muros, fast=True), bbox.extents(copias, fast=True)
    assert b.extmin.x - a.extmin.x == pytest.approx(dx) and b.extmin.y == pytest.approx(a.extmin.y) and b.size.isclose(a.size)


def test_cada_planta_de_tomacorrientes_junto_a_la_suya(casa, tmp_path):
    """Dos plantas lado a lado: luces, luces, tomacorrientes, tomacorrientes. Si están lejos, cada una junto a la suya."""
    ruta, p = casa
    n = p.niveles[0]
    for corrida in (40, 2000):
        doc = ezdxf.readfile(ruta)
        for e in list(doc.modelspace()):
            doc.modelspace().add_entity(otra := e.copy())
            otra.translate(corrida, 0, 0)
        alta = n.model_copy(update={"id": "alta", "nombre": "Planta alta", "origen_archivo": (n.origen_archivo[0] + corrida, n.origen_archivo[1])})
        dos = p.model_copy(update={"niveles": [n, alta], "recintos": [*p.recintos, *(r.model_copy(update={"id": f"{r.id}-a", "nivel_id": "alta"}) for r in p.recintos)]})
        agregar_electrico(doc, dos, "arq")
        x = {t.dxf.text.split(", ", 1)[1]: t.dxf.insert.x for t in doc.modelspace().query("TEXT") if t.dxf.text.startswith("PLANTA DE DISTRIBUCIÓN")}
        nombres = [f"{v.nombre.upper()} ({cual})" for cual in ("ILUMINACIÓN", "TOMACORRIENTES") for v in (n, alta)]
        orden = nombres if corrida == 40 else [nombres[0], nombres[2], nombres[1], nombres[3]]
        assert sorted(x, key=x.get) == orden


def test_copia_una_planta_metida_en_un_bloque():
    """La casa y otros dibujos en un solo bloque, dentro del marco de la hoja: se copia solo la casa."""
    doc = ezdxf.new("R2018")
    b = doc.blocks.new("TODO")
    b.add_lwpolyline([(0, 0), (8, 0), (8, 6), (0, 6)], close=True, dxfattribs={"layer": "0"})
    b.add_lwpolyline([(40, 0), (48, 0), (48, 6), (40, 6)], close=True)
    b.add_lwpolyline([(-5, -5), (90, -5), (90, 60), (-5, 60)], close=True)
    doc.modelspace().add_blockref("TODO", (100, 100), dxfattribs={"layer": "MUROS"})
    piezas, caja = piezas_de(list(doc.modelspace()), (98, 98, 110, 108))
    assert caja == (98, 98, 110, 108)
    copiar(doc, piezas, 200)
    [_, x] = doc.modelspace()
    c = bbox.extents([x], fast=True)
    assert x.dxf.layer == "MUROS" and (c.extmin.x, c.extmin.y, c.extmax.x, c.extmax.y) == (300, 100, 308, 106) and not doc.audit().errors


def test_arquitectura_intacta(dibujado):
    original, plano, _ = dibujado
    assert not plano.audit().errors and not plano.audit().fixes
    nuevos = {x.dxf.handle: x for x in plano.modelspace()}
    for x in original.modelspace():
        copia = nuevos.pop(x.dxf.handle)
        assert (copia.dxftype(), copia.dxfattribs()) == (x.dxftype(), x.dxfattribs())
    assert {x.dxf.layer for x in nuevos.values()} - {x.dxf.layer for x in original.modelspace()} == {
        c.nombre for k, c in catalogo().capas.items() if k not in ("detectores", "ubicacion")}, "una casa no lleva detectores"
    assert {b.name for b in original.blocks} <= {b.name for b in plano.blocks}
    assert {c.dxf.name for c in original.layers} <= {c.dxf.name for c in plano.layers}


def test_laminas(dibujado):
    """Una de luces, una de tomacorrientes y una de cuadros, a escala, con la marca y sin lo de la otra."""
    _, plano, p = dibujado
    hojas = [plano.layout(n) for n in plano.layouts.names() if n.startswith("E")]
    assert [h.name for h in hojas] == ["E1 ILUMINACIÓN", "E2 TOMACORRIENTES", "E3 CUADROS Y UNIFILAR", "E4 DETALLES Y TELECOMUNICACIONES", "E5 DETALLES Y NOTAS DE OBRA"]
    assert [next(t.dxf.text for t in h.query("TEXT") if " DE " in t.dxf.text and t.dxf.text[0].isdigit()) for h in hojas] == [f"{i} DE 5" for i in range(1, 6)]
    f = p.niveles[0].metros_por_unidad.valor
    for h, oculta, muestra in zip(hojas, ("E-TOMAS", "E-LUCES", None), ("E-LUCES", "E-TOMAS", "E-CUADROS")):
        textos = [t.dxf.text for t in h.query("TEXT")]
        assert MARCA in textos
        escala = int(next(t for t in textos if t.startswith("ESCALA")).split(":")[1])
        v = [x for x in h.query("VIEWPORT") if x.dxf.id != 1]
        assert v[0].dxf.view_height * f * 1000 / v[0].dxf.height == pytest.approx(escala)
        assert muestra not in v[0].frozen_layers and (oculta is None or oculta in v[0].frozen_layers)
        assert all(15 <= x.dxf.center.x - x.dxf.width / 2 and x.dxf.center.x + x.dxf.width / 2 <= 826 - cajetin.ANCHO for x in v), "tapa el cajetín"
        assert all(15 <= x.dxf.center.y - x.dxf.height / 2 and x.dxf.center.y + x.dxf.height / 2 <= 579 for x in v)
    assert len([x for x in hojas[0].query("VIEWPORT") if x.dxf.id != 1]) == 2, "el resumen va en la primera lámina"


def test_detectores_en_apartamento(casa):
    ruta, p = casa
    assert not any(clase(d.tipo) == "detector" for d in p.dispositivos)
    campos = campos_de_plano(ruta)
    campos["requisitos"] = campos["requisitos"].model_copy(update={"tipo_vivienda": "apartamento"})
    a = Proyecto(**proponer(campos))
    det, tipos = [d for d in a.dispositivos if clase(d.tipo) == "detector"], {r.id: r.tipo.valor for r in a.recintos}
    [c] = [c for c in a.circuitos if c.uso == "humo"]
    assert {d.circuito_id for d in det} == {c.id} and [d.id for d in a.dispositivos if d.circuito_id == c.id] == [d.id for d in det]
    cuartos = [r for r in tipos if tipos[r] == "dormitorio"]
    assert sorted(tipos[d.recinto_id] == "dormitorio" for d in det) == [False] + [True] * len(cuartos)
    otros = [d for d in a.dispositivos if clase(d.tipo) == "luz"]
    assert all(math.dist(d.posicion, x.posicion) >= 0.5 for d in det for x in otros)
    assert not [h for h in revisar(a) if h["codigo"] == "sin-detector"]
    sin = a.model_copy(update={"dispositivos": [d for d in a.dispositivos if clase(d.tipo) != "detector"]})
    assert len([h for h in revisar(sin) if h["codigo"] == "sin-detector"]) == len(cuartos) + 1


def test_plano_y_json_coinciden(dibujado):
    _, plano, p = dibujado
    msp, [n] = plano.modelspace(), p.niveles
    escala = n.metros_por_unidad.valor
    puestos, dx = {}, corrimiento(plano)
    for x in msp.query("INSERT"):
        if x.dxf.name.startswith("E_") and x.attribs:
            puestos.setdefault(x.get_attrib_text("ID"), x)
    assert puestos.keys() == {d.id for d in p.dispositivos} | {"TA"}
    for d in p.dispositivos:
        x = puestos[d.id]
        assert x.get_attrib_text("CIRCUITO") == (d.circuito_id or "") and x.dxf.name == f"E_{d.tipo.upper().replace('-', '_')}"
        esperado = [n.origen_archivo[i] + d.posicion[i] / escala for i in (0, 1)]
        assert math.dist((x.dxf.insert.x - (0 if clase(d.tipo) in ("luz", "apagador", "medidor") else dx), x.dxf.insert.y), esperado) < 1e-6
    textos = [t.dxf.text for t in msp.query("TEXT")]
    assert textos.count(MARCA) == 3, "en cada planta y en los cuadros"


def test_cuadros_y_json_coinciden(dibujado):
    _, plano, p = dibujado
    textos = {t.dxf.text for t in plano.modelspace().query("TEXT[layer=='E-CUADROS']")}
    condiciones, supuestos = con_supuestos(p.requisitos.condiciones)
    filas = cuadros.de_circuitos(p, condiciones)
    assert len(filas) == len(p.circuitos)
    for f in filas:
        c, r = next(c for c in p.circuitos if c.id == f[1]), p.resultados.circuitos[f[1]]
        assert f[7] == str(r.interruptor_a.valor) and f[8].split()[0] == r.calibre_fase.valor and f[13] == f"{c.longitud_m.valor:.1f}".replace(".", ",")
        assert set(f) - {""} <= textos
    tabla = dict(cuadros.resumen(p, condiciones))
    assert tabla["INTERRUPTOR PRINCIPAL"] == f"2P-{p.resultados.tableros['T1'].interruptor_a.valor} A" and tabla["LONGITUD (m)"] == "40,0"
    notas = " ".join(cuadros.notas(p, condiciones, supuestos))
    assert "A UNA DISTANCIA DE 40 m" in notas and cuadros.REVISAR not in notas
    assert "10 000 A (SUPUESTO)" in textos and cuadros.REVISAR not in textos, "todo tiene un valor"
    unifilar = " ".join(t.dxf.text for t in plano.modelspace().query("TEXT[layer=='E-UNIFILAR']"))
    assert all(f"{c.id}  {c.descripcion.upper()}" in unifilar for c in p.circuitos)


def test_cuadros_no_tapan_nada(dibujado):
    original, plano, _ = dibujado
    planta = bbox.extents(original.modelspace(), fast=True)
    lado = bbox.extents(plano.modelspace().query("*[layer=='E-CUADROS'|layer=='E-UNIFILAR']"), fast=True)
    assert not planta.has_overlap(lado)
    copia = bbox.BoundingBox([(v.x + corrimiento(plano), v.y) for v in (planta.extmin, planta.extmax)])
    assert not copia.has_overlap(lado) and not copia.has_overlap(planta)
    assert espacio_libre([(0, 0, 10, 10), (12, 0, 13, 5), (30, 20, 40, 30), (900, 0, 901, 1)], 5, 0, 10, 20, 1) == 14


def test_dibujar_sobre_uno_ya_dibujado(casa, tmp_path):
    """Si el original ya trae capas o bloques con nuestros nombres, no se tocan."""
    ruta, p = casa
    escribir_electrico(ruta, p, "arq", uno := tmp_path / "uno.dxf")
    doc = ezdxf.readfile(uno)
    antes = len(doc.modelspace())
    agregar_electrico(doc, p, "arq")
    assert "E-TOMAS_" in doc.layers and "E_TOMA_" in doc.blocks and len(doc.modelspace()) > antes and not doc.audit().errors


def test_por_consola(casa, tmp_path, capsys):
    ruta, _ = casa
    (tmp_path / "p.json").write_text(Proyecto(**campos_de_plano(ruta)).model_dump_json())
    assert main(["proponer", str(tmp_path / "p.json"), str(tmp_path / "q.json")]) == 0
    assert "circuitos propuestos" in capsys.readouterr().out
    assert main(["electrico", str(ruta), str(tmp_path / "q.json"), "arq", str(tmp_path / "e.dxf")]) == 0
    assert ezdxf.readfile(tmp_path / "e.dxf").modelspace().query("INSERT[layer=='E-TOMAS']")


# --- Servidor ---

def envio(d, **otros):
    return {"base": d["numero"], "tableros": [{k: t[k] for k in ("id", "nivel_id", "posicion", "rotacion_grados")} for t in d["tableros"]],
            "dispositivos": [{**{k: x[k] for k in ("id", "nivel_id", "tipo", "posicion", "rotacion_grados", "circuito_id", "controla")},
                              "altura_m": x["altura_m"]["valor"]} for x in d["dispositivos"]], **otros}


def test_de_la_propuesta_al_plano(web, cfg, listo):  # noqa: F811
    p, a, r = listo
    procesar(cfg)
    ruta = f"/api/proyectos/{p}/diseno"
    assert web.get(ruta).json()["propuesto"] and web.get(f"/api/proyectos/{p}").json()["diseno"]["pendientes"] == 0, "se propone sola al aprobar los recintos"
    assert web.post(f"{ruta}/propuesta", json={"base": r["numero"] + 5}).status_code == 409
    assert web.post(f"{ruta}/propuesta", json={"base": r["numero"]}).json() == {"numero": r["numero"] + 1}
    d = web.get(ruta).json()
    assert d["propuesto"] and d["recintos_aprobados"] and not any(h["bloquea"] for h in d["hallazgos"])
    assert web.put(ruta, json=envio(d)).json() == {"numero": d["numero"]}, "sin cambios no hay revisión nueva"

    # Corregir: mover uno, quitar otro y poner el medidor.
    e = envio(d)
    e["dispositivos"][0]["posicion"][1] += 0.5
    quitado = e["dispositivos"].pop(1)["id"]
    e["dispositivos"].append({"id": "m1", "nivel_id": d["niveles"][0]["id"], "tipo": "medidor", "posicion": [2, 1], "rotacion_grados": 0,
                              "altura_m": 1.7, "circuito_id": None, "controla": []})
    assert web.put(ruta, json=e).json() == {"numero": d["numero"] + 1}
    assert web.put(ruta, json=e).status_code == 409
    n = web.get(ruta).json()
    assert quitado not in {x["id"] for x in n["dispositivos"]}
    assert [x["procedencia"]["origen"] for x in (n["dispositivos"][0], n["dispositivos"][1])] == ["ingeniero", "propuesto"]
    assert n["tableros"][0]["longitud_alimentador_m"]["valor"] > 0
    calculo = web.get(f"/api/proyectos/{p}/calculo").json()
    assert calculo["disenado"] and calculo["tableros"][0]["resultados"]["caida_pct"]["valor"] is not None

    aprobar_ = {"sha256": n["sha256"], "clave": CLAVE, "etapa": "diseno"}
    assert web.get(f"/api/archivos/{a}/electrico").status_code == 404
    assert web.post(f"/api/proyectos/{p}/aprobaciones", json={**aprobar_, "clave": "otra clave larga"}).status_code == 400
    assert web.post(f"/api/proyectos/{p}/aprobaciones", json=aprobar_).status_code == 201
    assert web.get(f"/api/proyectos/{p}").json()["recintos"]["aprobacion"], "la de recintos sigue valiendo"
    acierto = web.get(ruta).json()["aprobacion"]["acierto"]
    assert (acierto["movidos"], acierto["eliminados"], acierto["agregados"]) == (1, 1, 1) and "correcciones" not in acierto
    [guardado] = filas(cfg, "SELECT acierto FROM aprobaciones WHERE etapa = 'diseno'")
    assert len(guardado["acierto"]["correcciones"]) == 3

    procesar(cfg)
    [plano] = web.get(f"/api/proyectos/{p}").json()["diseno"]["planos"]
    assert plano["estado"] == "listo"
    bajado = web.get(f"/api/archivos/{a}/electrico")
    assert bajado.status_code == 200 and "BORRADOR" in bajado.headers["content-disposition"]
    doc = ezdxf.read(io.StringIO(bajado.text))
    assert {x.get_attrib_text("ID") for x in doc.modelspace().query("INSERT[layer=='E-TOMAS']") if x.attribs} == {
        x["id"] for x in n["dispositivos"] if x["tipo"].startswith("toma")}
    assert web.get(f"/api/archivos/{a}/control").status_code == 200, "el de control sigue disponible"

    # Cambiar un dato eléctrico cambia el plano: hay que aprobar de nuevo.
    web.put(f"/api/proyectos/{p}/requisitos", json=datos(n["numero"], equipos=[equipo(tipo="aire-acondicionado", carga_w=2000, volts=240, con_neutro=False)]))
    d = web.get(f"/api/proyectos/{p}").json()
    assert d["diseno"]["aprobacion"] is None and d["recintos"]["aprobacion"]
    assert d["diseno"]["pendientes"] == 1, "el aire no tiene cuarto: su circuito está vacío"
    n = web.get(ruta).json()
    assert web.post(f"/api/proyectos/{p}/aprobaciones", json={**aprobar_, "sha256": n["sha256"]}).status_code == 400


def test_cambios_que_no_se_aceptan(web, listo):  # noqa: F811
    p, _, r = listo
    ruta = f"/api/proyectos/{p}/diseno"
    web.post(f"{ruta}/propuesta", json={"base": r["numero"]})
    d = web.get(ruta).json()

    def con(**k):
        e = json.loads(json.dumps(envio(d)))
        e["dispositivos"][0].update(k)
        return e
    for malo in (con(tipo="nave"), con(tipo="tablero"), con(nivel_id="otro"), con(circuito_id="C99"), con(controla=["nadie"]), con(posicion=[1e9, 0]),
                 con(altura_m=-1), con(extra=1), con(id=d["dispositivos"][1]["id"]), envio(d, base=0), envio(d, tablero={"nivel_id": "x", "posicion": [0, 0], "rotacion_grados": 0})):
        assert web.put(ruta, json=malo).status_code in (400, 422), malo
    assert web.get(ruta).json()["numero"] == d["numero"]


def test_corregir_recintos_despues_del_diseno(web, listo):  # noqa: F811
    p, _, r = listo
    ruta = f"/api/proyectos/{p}/diseno"
    web.post(f"{ruta}/propuesta", json={"base": r["numero"]})
    n = web.get(ruta).json()
    c = cambios({**r, "numero": n["numero"]})
    c["recintos"] = c["recintos"][1:]
    assert web.put(f"/api/proyectos/{p}/recintos", json=c).status_code == 200
    d = web.get(ruta).json()
    assert not d["recintos_aprobados"] and len(d["dispositivos"]) == len(n["dispositivos"])
    assert any(x["recinto_id"] is None for x in d["dispositivos"][:4])
    assert web.put(ruta, json=envio(d)).status_code == 400, "primero los recintos"


def test_los_datos_rehacen_solo_lo_que_nadie_corrigio(web, listo):  # noqa: F811
    p, _, r = listo
    ruta, datos_ = f"/api/proyectos/{p}/diseno", f"/api/proyectos/{p}/requisitos"
    cocina = next(x["id"] for x in r["recintos"] if (x["tipo"]["valor"] or "").startswith("cocina"))
    aire = equipo(tipo="aire-acondicionado", recinto_id=cocina, carga_w=2000, volts=240, con_neutro=False)
    n = web.put(datos_, json=datos(r["numero"], equipos=[aire])).json()["numero"]
    d = web.get(ruta).json()
    assert n == r["numero"] + 1 and not any(h["bloquea"] for h in d["hallazgos"]), "en una sola revisión y con la salida del aire ubicada"
    assert any(x["circuito_id"] == next(c["id"] for c in d["circuitos"] if c["uso"] == "climatizacion") for x in d["dispositivos"])

    e = envio(d)
    e["dispositivos"][0]["posicion"][1] += 0.5
    assert web.put(ruta, json=e).status_code == 200
    corregido = web.get(ruta).json()
    # Pasar a apartamento agrega los detectores y no pierde la corrección; volver a casa los quita.
    n = web.put(datos_, json=datos(corregido["numero"], equipos=[aire], tipo_vivienda="apartamento")).json()["numero"]
    d = web.get(ruta).json()
    assert d["dispositivos"][0]["posicion"] == corregido["dispositivos"][0]["posicion"]
    assert any(x["tipo"] == "detector-humo" for x in d["dispositivos"]) and not any(h["bloquea"] for h in d["hallazgos"])
    web.put(datos_, json=datos(n, equipos=[aire], tipo_vivienda="casa"))
    d = web.get(ruta).json()
    assert not any(h["bloquea"] for h in d["hallazgos"]) and d["dispositivos"][0]["posicion"] == corregido["dispositivos"][0]["posicion"]


def test_una_casa_grande_se_puede_guardar(web, listo):  # noqa: F811
    p, _, _ = listo
    d = web.get(f"/api/proyectos/{p}/diseno").json()
    e = envio(d)
    e["dispositivos"] += [{**e["dispositivos"][0], "id": f"x{i}"} for i in range(200)]
    assert len(json.dumps(e)) > 20_000 and web.put(f"/api/proyectos/{p}/diseno", json=e).status_code == 200


def test_el_worker_no_puede_aprobar_el_diseno(base_datos):
    """La migración nueva no le da más permisos."""
    with base.conectar(base_datos) as con:
        assert not con.execute("SELECT has_table_privilege('electricos_worker', 'aprobaciones', 'INSERT') AS x").fetchone()["x"]


def test_reglas_de_ubicacion_en_borrador():
    r = cargar()
    assert all(r.por_id[i].estado == "borrador" for i in ("tomas-paredes", "tomas-encimera", "tomas-lugares", "iluminacion-minima", "telecomunicaciones", "ubicacion-tablero"))


@pytest.mark.parametrize("mueble,donde", [(("sofa", (2.0, 0.5)), (2.0, 3.0)), (("cama", (3.0, 1.6)), (0.0, 1.6)), (None, None)], ids=["sofa", "cama", "sin-muebles"])
def test_televisor_frente_al_sofa_o_la_cama(mueble, donde):
    """Un cuarto de 4 x 3 sin televisor dibujado."""
    from types import SimpleNamespace as N

    from electricos.diseno.propuesta import Proponente
    r = N(id="r1", nivel_id="N1", tipo=N(valor="sala"), exterior=N(valor=False), poligono=[(0, 0), (4, 0), (4, 3), (0, 3)])
    muebles = [N(recinto_id="r1", tipo=mueble[0], posicion=mueble[1])] if mueble else []
    p = Proponente(N(niveles=[N(id="N1")], recintos=[r], aberturas=[], muebles=muebles, dispositivos=[]))
    assert p.enfrente(r) is None if donde is None else p.paredes["r1"].punto(p.enfrente(r))[0] == donde


# --- Tablero, acometida y telecomunicaciones ---


def test_espacios_del_tablero(casa):
    _, p = casa
    t, c = p.tableros[0], cargar().por_id["criterio-espacios"].parametros
    q, circuitos = cuadros.panel(p, t), {i for x in p.circuitos for i in x.posiciones}
    assert not {*q.supresor} & circuitos and len(q.supresor) == 2
    assert {*q.supresor, *circuitos, *q.libres} == {*range(1, q.total + 1)} and q.usados + len(q.libres) == q.total
    assert len(q.libres) >= q.total * c["libre"] and q.total in c["espacios"] and q.barras_a >= p.resultados.tableros[t.id].interruptor_a.valor
    menores = [n for n in c["espacios"] if n < q.total]
    assert all(n < max(circuitos | {*q.supresor}) or n - q.usados < n * c["libre"] for n in menores), "es el más pequeño que sirve"
    assert cuadros._seguidos([12, 14, 15, 16, 20, 21]) == "12, 14 A 16, 20, 21"


def test_tablero_que_no_cabe(casa):
    """Más circuitos que el tablero más grande: no se inventa un tamaño."""
    _, p = casa
    muchos = [p.circuitos[0].model_copy(update={"id": f"X{i}", "posiciones": [i]}) for i in range(1, 45)]
    q = cuadros.panel(p.model_copy(update={"circuitos": muchos}), p.tableros[0])
    assert q.total is None and q.libres == []


def test_tubo_de_la_acometida(casa, dibujado):
    """Los cuatro conductores, con la tierra de equipos, caben al 40 %, y no cabrían en el tubo anterior. La del electrodo va por fuera."""
    _, p = casa
    r, tabla = p.resultados.tableros[p.tableros[0].id], cargar().por_id["llenado-tubo"].parametros
    con, tubos = tabla["conductores"]["XHHW"], tabla["tubos"]["PVC"]
    area = 3 * con[r.calibre_fase.valor] + con[r.calibre_tierra_equipos.valor]
    assert r.calibre_neutro.valor == r.calibre_fase.valor and r.tubo.reglas == ["llenado-tubo"]
    assert r.tubo.valor == next(k for k, total in tubos.items() if area <= total * tabla["maximo"]["3"])
    textos = [t.dxf.text for t in dibujado[1].modelspace().query("TEXT[layer=='E-UNIFILAR']")]
    assert any(f"TUBO {r.tubo.valor} PVC" in t for t in textos) and not any(f"TUBO {REVISAR}" in t for t in textos)


def test_bajante_metalico(casa):
    """El tubo expuesto es EMT, que por dentro no mide lo mismo que el PVC."""
    _, p = casa
    r, tabla = p.resultados.tableros[p.tableros[0].id], cargar().por_id["llenado-tubo"].parametros
    area = 3 * tabla["conductores"]["XHHW"][r.calibre_fase.valor]
    assert detalles.tubo_de(p, "EMT") == next(k for k, total in tabla["tubos"]["EMT"].items() if area <= total * tabla["maximo"]["3"]) + " EMT"
    sin = p.resultados.model_copy(update={"tableros": {k: t.model_copy(update={"calibre_fase": None}) for k, t in p.resultados.tableros.items()}})
    assert detalles.tubo_de(p.model_copy(update={"resultados": sin}), "EMT") == REVISAR


def test_unifilar_de_telecomunicaciones(casa, dibujado):
    _, p = casa
    lista, c = telecom.salidas(p), cargar().por_id["criterio-telecom"].parametros
    assert len(lista) == sum(d.tipo == "telecom" for d in p.dispositivos) and lista
    assert sum(tele for _, tele, _ in lista) == sum(d.tipo == "toma-tv" for d in p.dispositivos)
    textos = [t.dxf.text for t in dibujado[1].modelspace().query("TEXT[layer=='E-DETALLES']")]
    assert sum(t.startswith(c["red"]) for t in textos) == len(lista) and all(m > 0 for *_, m in lista)
    sin = p.model_copy(update={"dispositivos": [d for d in p.dispositivos if d.tipo != "caja-telecom"]})
    assert all(m is None for *_, m in telecom.salidas(sin)), "sin gabinete no hay de dónde medir"


@pytest.mark.parametrize("altura, revisar", [(1.8, False), (2.4, True)])
def test_altura_del_medidor(casa, tmp_path, altura, revisar):
    ruta, p = casa
    m = p.dispositivos[0].model_copy(update={"id": "M99", "tipo": "medidor", "altura_m": p.dispositivos[0].altura_m.model_copy(update={"valor": altura, "estado": "propuesto"})})
    p = p.model_copy(update={"dispositivos": [*(d for d in p.dispositivos if d.tipo != "medidor"), m]})
    escribir_electrico(ruta, p, "arq", salida := tmp_path / "e.dxf")
    [t] = [t.dxf.text for t in ezdxf.readfile(salida).modelspace().query("TEXT[layer=='E-DETALLES']") if t.dxf.text.startswith("MEDIDOR, A ")]
    assert (REVISAR in t) == revisar


def test_simbologia(casa):
    """Cada fila dice tensión, potencia, amperios y altura, y salen de la regla o del circuito."""
    _, p = casa
    a, filas = cargar().por_id["criterio-aparatos"].parametros, cuadros.simbologia(p)
    por = {f[0]: f for f in filas}
    assert {*por} == {d.tipo for d in p.dispositivos} | {"tablero"} and all(len(f) == len(cuadros.SIMBOLOGIA) for f in filas)
    assert por["luz"][2:5] == ["120", f"{a['luces_w']['luz']} W", "0,12 A"] and por["toma"][4] == "15 A" and por["apagador"][4] == "15 A"
    for tipo in ("toma-240", "salida-equipo"):
        suyos = {d.circuito_id for d in p.dispositivos if d.tipo == tipo}
        assert len([f for f in filas if f[0] == tipo]) == len(suyos)
        for id_ in suyos:
            c, r = next(c for c in p.circuitos if c.id == id_), p.resultados.circuitos[id_]
            [f] = [f for f in filas if f[1].endswith(f", {id_}")]
            assert f[2] == str(c.volts) and f[3] == ("PREVISTA" if c.uso == "prevista" else f"{cuadros.numero(c.carga_w.valor)} W")
            assert int(f[4].split()[0]) >= r.interruptor_a.valor
    sin = p.model_copy(update={"circuitos": [c.model_copy(update={"carga_w": c.carga_w.model_copy(update={"valor": None})}) for c in p.circuitos]})
    assert all(f[3] in (REVISAR, "PREVISTA") for f in cuadros.simbologia(sin) if f[0] in ("toma-240", "salida-equipo")), "sin placa no se inventa"


def test_zanja(casa, dibujado):
    _, p = casa
    m, c = (cargar().por_id[i].parametros for i in ("enterrado-minimo", "criterio-zanja"))
    assert c["cubierta_m"] >= m["casa_m"] and c["cubierta_m"] > m["cinta_m"]
    plano, f = dibujado[1], p.niveles[0].metros_por_unidad.valor
    textos = {t.dxf.text: t for t in plano.modelspace().query("TEXT[layer=='E-DETALLES']")}
    assert f"ACOMETIDA ELÉCTRICA: TUBO {detalles.tubo_de(p, 'PVC')}" in textos
    # Lo que mide el dibujo es lo que dice la cota, a 1:10.
    [cinta] = [x for x in plano.modelspace().query("LWPOLYLINE[layer=='E-DETALLES']") if x.dxf.linetype == "DASHED" and x.dxf.lineweight == 50]
    tubos = sorted((x for x in plano.modelspace().query("CIRCLE[layer=='E-DETALLES']")), key=lambda x: abs(x.dxf.center.y - cinta.get_points()[0][1]) + abs(x.dxf.center.x - cinta.get_points()[0][0]))[:2]
    assert (cinta.get_points()[0][1] - tubos[0].dxf.center.y - tubos[0].dxf.radius) * f / 5 == pytest.approx(m["cinta_m"], abs=1e-6)
    assert (abs(tubos[1].dxf.center.x - tubos[0].dxf.center.x) - 2 * tubos[0].dxf.radius) * f / 5 == pytest.approx(c["separacion_m"], abs=1e-6)


def test_cuadros_y_detalles_caben(dibujado):
    """Nada de lo dibujado queda fuera de las ventanas de su lámina."""
    plano = dibujado[1]
    ventanas = []
    for hoja in ("E3 CUADROS Y UNIFILAR", "E4 DETALLES Y TELECOMUNICACIONES", "E5 DETALLES Y NOTAS DE OBRA"):
        [v] = [x for x in plano.layout(hoja).query("VIEWPORT") if x.dxf.id != 1]
        (x, y), alto = v.dxf.view_center_point.vec2, v.dxf.view_height
        ancho = alto * v.dxf.width / v.dxf.height
        ventanas.append((x - ancho / 2, y - alto / 2, x + ancho / 2, y + alto / 2))
    llenas = set()
    for e in plano.modelspace().query("*[layer=='E-CUADROS' | layer=='E-DETALLES' | layer=='E-UNIFILAR']"):
        c = bbox.extents([e], fast=True)
        dentro = [i for i, (x0, y0, x1, y1) in enumerate(ventanas) if x0 <= c.extmin.x and y0 <= c.extmin.y and c.extmax.x <= x1 and c.extmax.y <= y1]
        assert dentro, e.dxf.get("text", e)
        llenas |= {*dentro}
    assert llenas == {0, 1, 2}


def test_cada_tuberia_lleva_sus_conductores():
    """Fase, neutro y tierra: tres rayas y las tres cortas del símbolo de tierra, y el lector las reconoce."""
    from electricos.diseno.plano import _marcas
    from electricos.extract.electrico import son_conductores

    class Hoja:
        def __init__(self):
            self.rayas = []

        def linea(self, a, b, capa):
            self.rayas.append((a, b))
    for fin in ((3, 0), (0, 3), (-2, 2)):
        z = Hoja()
        _marcas(z, (0, 0), fin, 3, "x")
        assert len(z.rayas) == 6
        trazo = "".join("M" + "L".join(f"{(x + 5) * 300:.0f} {(y + 5) * 300:.0f}" for x, y in r) for r in z.rayas)
        assert son_conductores(trazo)
    corta = Hoja()
    _marcas(corta, (0, 0), (0.3, 0), 3, "x")
    assert not corta.rayas, "en un tramo tan corto taparían los símbolos"


# --- Los patrones de los planos de la oficina ---

def test_una_sola_llegada_por_circuito(casa):
    for lista in rutas(casa[1]).values():
        assert [a for a, _, _ in lista].count(TABLERO) == 1 and len({b for _, b, _ in lista}) == len(lista)


def test_letras_del_abecedario():
    assert [letra(i) for i in (0, 11, 12, 15, 27, 28)] == ["A", "L", "LL", "Ñ", "Z", "A1"]


def _con_apagadores(p, *apagadores):
    """Tres luces en fila desde el tablero, a, b y c, y lo que las enciende: (id, tipo, x, luces)."""
    luz = next(d for d in p.dispositivos if d.tipo == "luz")
    luces = [luz.model_copy(update={"id": i, "posicion": (x, 0.0)}) for i, x in (("a", 0.0), ("b", 3.0), ("c", 6.0))]
    nuevos = [luz.model_copy(update={"id": i, "tipo": t, "posicion": (x, 1.0), "controla": list(q), "circuito_id": luz.circuito_id}) for i, t, x, q in apagadores]
    tramos = {luz.circuito_id: [(TABLERO, "a", 1.0), ("a", "b", 4.0), ("b", "c", 7.0)]}
    return control(p.model_copy(update={"dispositivos": luces + nuevos}), tramos)


def test_conductores_de_los_apagadores(casa):
    """Fase, neutro y tierra van en toda la ruta; aquí se cuenta lo que agrega cada apagador."""
    p = casa[1]
    m = _con_apagadores(p, ("s1", "apagador", 0, "a"), ("s2", "apagador", 6, "bc"))
    assert m.letras == {"a": "A", "b": "B", "c": "B"} and m.apagadores == {"s1": "A", "s2": "B"}
    assert m.bajadas == {"s1": ("a", 4), "s2": ("c", 4)}, "fase, retorno, neutro de previsión y tierra"
    assert m.retornos == {("b", "c"): 1}, "el retorno vuelve de c hasta b"
    m = _con_apagadores(p, ("s1", "apagador-3v", 0, "abc"), ("s2", "apagador-3v", 6, "abc"))
    assert m.apagadores == {"s1": "3A", "s2": "3A"} and m.bajadas == {"s1": ("a", 5), "s2": ("c", 5)}, "dos viajeros"
    assert m.retornos == {("a", "b"): 3, ("b", "c"): 3}, "dos viajeros y el retorno"
    m = _con_apagadores(p, ("s1", "apagador", 0, "ab"), ("s2", "apagador", 3, "ab"), ("s3", "apagador", 6, "c"))
    assert m.letras == {"a": "A", "b": "A", "c": "B"}
    assert _con_apagadores(p).letras == {}, "sin apagador no hay letra"


def test_rotulos_como_los_de_la_oficina(dibujado):
    _, plano, p = dibujado
    msp = plano.modelspace()
    m, luces = control(p, rutas(p)), [t.dxf.text for t in msp.query("TEXT[layer=='E-TEXTOS-LUCES']")]
    for rotulo in {*m.letras.values(), *m.apagadores.values()}:
        assert luces.count(rotulo) == [*m.letras.values(), *m.apagadores.values()].count(rotulo) + (rotulo == "A"), rotulo  # y la A de la simbología
    llegadas = [t.dxf.text for x in ("LUCES", "TOMAS") for t in msp.query(f"TEXT[layer=='E-CIRCUITOS-{x}']")]
    for c in p.circuitos:
        assert llegadas.count(f"TA/ {'-'.join(map(str, c.posiciones))}") == (1 if any(d.circuito_id == c.id for d in p.dispositivos) else 0) + (c.posiciones == [1])
    # La S se lee derecha aunque la pared esté girada, y va en la capa de su símbolo.
    eses = [a for x in msp.query("INSERT[layer=='E-APAGADORES']") for a in x.attribs if a.dxf.tag == "SIMBOLO"]
    assert eses and {(a.dxf.text, a.dxf.rotation, a.dxf.layer) for a in eses} == {("S", 0, "E-APAGADORES")}
    altas = [t.dxf.text for t in msp.query("TEXT[layer=='E-TEXTOS-TOMAS']")]
    assert altas.count("1,80 m S.N.P.T.") >= sum(d.tipo == "toma-tv" for d in p.dispositivos)
    arriba = [t.dxf.text for t in plano.layout("E1 ILUMINACIÓN").query("TEXT")]
    assert any(t.startswith("E1  PLANTA DE DISTRIBUCIÓN ELÉCTRICA, ") and t.endswith("(ILUMINACIÓN)") for t in arriba)
    detalles_ = " ".join(t.dxf.text for t in msp.query("TEXT[layer=='E-DETALLES']"))
    assert "CONEXIÓN DE APAGADORES" in detalles_ and "CONEXIÓN DE TOMACORRIENTES" in detalles_


@pytest.mark.parametrize("escrito", ["TA", "T1"])
def test_el_principal_se_reconoce_por_su_nombre(con_dos, escrito):
    """Aunque esté en la planta alta, y también en los planos de antes, que decían T1."""
    from electricos.diseno.historico import _tableros
    _, p = con_dos
    baja, alta = p.niveles
    t, otro = _tableros(p, [("tablero", baja, None, (1, 1), 0, None, "TB"), ("tablero", alta, None, (2, 2), 0, None, escrito)])
    assert (t.id, t.nivel_id, otro.id, otro.nivel_id) == ("T1", alta.id, "T2", baja.id)


def test_apagador_en_la_otra_planta(con_dos, tmp_path):
    """Una flecha en cada planta dice a dónde sigue la tubería."""
    ruta, p = con_dos
    baja, alta = p.niveles
    luz = next(d for d in p.dispositivos if d.tipo == "luz" and d.nivel_id == alta.id)
    s = next(d for d in p.dispositivos if d.tipo == "apagador" and d.nivel_id == baja.id)
    otro = s.model_copy(update={"id": "X1", "tipo": "apagador-3v", "controla": [luz.id], "circuito_id": luz.circuito_id})
    p = p.model_copy(update={"dispositivos": [*p.dispositivos, otro]})
    escribir_electrico(ruta, p, "arq", salida := tmp_path / "e.dxf")
    textos = [t.dxf.text for t in ezdxf.readfile(salida).modelspace().query("TEXT[layer=='E-CIRCUITOS-LUCES']")]
    m = control(p, rutas(p))
    assert f'SUBE A "{m.letras[luz.id]}"' in textos and f'BAJA A "S {m.apagadores["X1"]}"' in textos


def test_tubo_mayor_si_no_caben_los_retornos(casa, tmp_path):
    from types import SimpleNamespace

    from electricos.calc.motor import Motor
    from electricos.diseno.plano import _Planta
    p = casa[1]
    c = next(c for c in p.circuitos if c.uso == "iluminacion")
    z = SimpleNamespace(p=p, motor=Motor(p.requisitos.servicio, con_supuestos(p.requisitos.condiciones)[0]))
    assert _Planta.tubo_mayor(z, c.id, 3) == _Planta.tubo_mayor(z, c.id, 4) == "" and _Planta.tubo_mayor(z, c.id, 14).startswith("TUBO ")
    assert _Planta.tubo_mayor(z, c.id, 900) == f"TUBO {cuadros.REVISAR}"


def test_los_rotulos_buscan_lugar():
    o = Ocupado()
    lugares = alrededor((0, 0), 0.4, 0.1, 0.15)
    assert o.mejor(lugares, 0.4, 0.1) == lugares[0]
    assert o.mejor(lugares, 0.4, 0.1) == lugares[1], "el primero ya está tomado"
    # Los puntos del arco pasan por donde lo dibuja el DXF.
    q = arco((0, 0), (2, 0), 0.5)
    assert q[0] == pytest.approx((0, 0)) and q[-1] == pytest.approx((2, 0)) and q[12] == pytest.approx((1, -0.5))


# --- Lo que la oficina pone en todas sus casas ---

def test_circuitos_de_la_oficina(casa):
    _, p = casa
    usos = Counter(c.uso for c in p.circuitos)
    assert usos["tomas-cocina"] == 3 and usos["general"] >= 2 and usos["exteriores"] == 1
    con_salida = {d.circuito_id for d in p.dispositivos}
    assert all(c.id in con_salida for c in p.circuitos if c.uso in ("exteriores", "prevista", "secadora")), "ninguno vacío"
    assert {d.tipo for d in p.dispositivos if d.circuito_id == next(c.id for c in p.circuitos if c.uso == "exteriores")} == {"toma-exterior"}
    amperios = {c.equipo_id: p.resultados.circuitos[c.id].interruptor_a.valor for c in p.circuitos if c.uso == "prevista"}
    assert amperios["prevista-horno"] == 30 and amperios["prevista-aire-1"] == 20
    assert ("prevista-cargador" in amperios) == any(r.tipo.valor == "cochera" for r in p.recintos)
    calentador = next(c.id for c in p.circuitos if c.uso == "calentador")
    assert (p.resultados.circuitos[calentador].interruptor_a.valor, p.resultados.circuitos[calentador].calibre_tierra.valor) == (50, "8")


def test_las_previstas_y_los_exteriores_no_suman(casa):
    from electricos.calc.motor import Motor
    _, p = casa
    m = Motor(p.requisitos.servicio, con_supuestos(p.requisitos.condiciones)[0])
    todos, _ = m.demanda(p.circuitos)
    sin, _ = m.demanda([c for c in p.circuitos if c.uso not in ("exteriores", "prevista")])
    assert sum(todos.values()) == pytest.approx(sum(sin.values()))
    filas = {f[1]: f for f in cuadros.de_circuitos(p, con_supuestos(p.requisitos.condiciones)[0])}
    for c in p.circuitos:
        if c.uso == "prevista":
            assert filas[c.id][3:5] == ["PREVISTA", "PREVISTA"] and "-" in filas[c.id]
        if c.volts == 240:
            assert filas[c.id][-1] == "GFCI"


def test_lo_ya_guardado_no_cambia_de_circuitos(casa):
    """Una instalación anterior a estos criterios se queda como estaba al volver a guardarla."""
    _, p = casa
    campos = revisiones.campos_de(p)
    fuera = {c.id for c in p.circuitos if c.uso in ("exteriores", "prevista", "secadora")} | {[c.id for c in p.circuitos if c.uso == "tomas-cocina"][-1]}
    otro = next(c.id for c in p.circuitos if c.uso == "tomas-cocina")
    campos["circuitos"] = [c for c in p.circuitos if c.id not in fuera]
    campos["dispositivos"] = [d.model_copy(update={"circuito_id": otro}) if d.circuito_id in fuera and d.tipo.startswith("toma-") and d.tipo != "toma-240" else d
                              for d in p.dispositivos if d.circuito_id not in fuera or d.tipo != "toma-240"]
    n = asentar(campos)
    assert {c.id for c in n["circuitos"]} == {c.id for c in campos["circuitos"]}


def test_cambiar_los_cuartos_no_borra_las_previstas(casa):
    _, p = casa
    campos = revisiones.campos_de(p)
    campos["recintos"] = [r for r in p.recintos if r.tipo.valor != "dormitorio"]
    n = asentar(campos)
    assert {c.equipo_id for c in p.circuitos if c.uso == "prevista"} == {c.equipo_id for c in n["circuitos"] if c.uso == "prevista"}


def test_acometida_de_aluminio_con_tierra(casa):
    _, p = casa
    r, c = p.resultados.tableros["T1"], con_supuestos(p.requisitos.condiciones)[0]
    assert (c.material_acometida.valor, c.aislamiento_acometida.valor, c.material_conductor.valor) == ("aluminio", "XHHW-2", "cobre")
    assert r.calibre_tierra_equipos.valor and f"TIERRA {r.calibre_tierra_equipos.valor}" in cuadros.alimentacion(r, c, True)
    cobre = p.requisitos.condiciones.model_copy(update={"material_acometida": c.material_acometida.model_copy(update={"valor": "cobre"})})
    assert con_supuestos(cobre)[0].aislamiento_acometida.valor is None, "de cobre lleva el aislamiento de los circuitos"


def test_el_pedestal_no_ubica_el_medidor(casa, dibujado, tmp_path):
    from electricos.extract.electrico import leer_archivo
    ruta, p = casa
    textos = [t.dxf.text for t in dibujado[1].modelspace().query("TEXT[layer=='E-TABLERO']")]
    assert sum(t.startswith("PEDESTAL DE CONCRETO") for t in textos) == 1
    escribir_electrico(ruta, p, "arq", tmp_path / "e.dxf")
    assert "medidor" not in {f.tipo for f in leer_archivo(tmp_path / "e.dxf", "archivo-1").formas}


def test_apagadores_dobles_y_triples(casa):
    """Dos apagadores nunca quedan uno al lado del otro, y ninguno pasa de tres teclas."""
    _, p = casa
    m, suyos = control(p, rutas(p)), [d for d in p.dispositivos if clase(d.tipo) == "apagador"]
    assert all(len(m.apagadores[d.id].split(",")) <= 3 for d in suyos)
    assert any("," in m.apagadores[d.id] for d in suyos), "el del baño enciende el cielo y el lavamanos por separado"


def test_encimera_en_planta_abierta(casa):
    """La cocina que es parte de la sala también lleva falla a tierra en la encimera."""
    _, p = casa
    d = next(d for d in p.dispositivos if d.procedencia.metodo == "tomas-encimera")
    abierta = p.model_copy(update={"muebles": [], "recintos": [r.model_copy(update={"tipo": r.tipo.model_copy(update={"valor": "sala-comedor"})}) if r.id == d.recinto_id else r for r in p.recintos]})
    from electricos.diseno.asentar import necesita_gfci
    assert necesita_gfci(abierta, d, cargar())


def test_notas_de_obra_y_detalles(dibujado):
    msp = dibujado[1].modelspace()
    textos = [t.dxf.text for t in msp.query("TEXT")]
    for t in ("PUNTOS OBLIGATORIOS EN LA OBRA", "DETALLE DE TIERRA EN CAJAS DE PASO, SIN ESCALA", "DETALLE DE PREVISTAS PARA TELEVISOR DE PARED, SIN ESCALA",
              "DETALLE DEL GABINETE DE TELECOMUNICACIONES, SIN ESCALA", "DETALLE DE CONEXIÓN DEL AIRE ACONDICIONADO, SIN ESCALA"):
        assert t in textos
    assert all(textos), "sin textos vacíos"


def test_una_encimera_corta_no_deja_circuitos_vacios(casa):
    """Con dos tomacorrientes en la encimera no se pone el tercer circuito de cocina."""
    _, p = casa
    campos = revisiones.campos_de(p) | {"dispositivos": [], "circuitos": [], "tableros": []}
    cocina = next(r for r in p.recintos if r.tipo.valor == "cocina")
    x, y = (min(q[i] for q in cocina.poligono) for i in (0, 1))
    chica = cocina.model_copy(update={"poligono": [(x, y), (x + 1.6, y), (x + 1.6, y + 1.6), (x, y + 1.6)]})
    campos["recintos"] = [chica if r.id == cocina.id else r for r in p.recintos]
    campos["muebles"] = [m for m in p.muebles if m.recinto_id != cocina.id]
    campos["aberturas"] = [a for a in p.aberturas if cocina.id not in a.recintos]
    n = proponer(campos)
    usados, suyos = {d.circuito_id for d in n["dispositivos"]}, [c.id for c in n["circuitos"] if c.uso == "tomas-cocina"]
    assert len(suyos) >= 2 and all(i in usados for i in suyos[2:])
