"""La base de conocimiento: leer planos eléctricos ya hechos, entregar proyectos y aprender solo de eso."""
import io
import math
from collections import Counter

import ezdxf
import pytest
from shapely import Polygon
from sinteticos import dwg, lamina_en_bloque
from test_aprender import aprobar_casa
from test_diseno import campos_de_plano, casa  # noqa: F401
from test_recintos import planta_dxf, procesar  # noqa: F401
from test_servidor import CLAVE, anonimo, cfg, crear, filas, web  # noqa: F401

from ezdxf.enums import TextEntityAlignment
from electricos.diseno.catalogo import clase
from electricos.diseno.criterios import Criterios, diferencia, sugerir
from electricos.diseno.historico import con_retoques, cuentas, de_plano
from electricos.diseno.plano import escribir_electrico
from electricos.extract.electrico import altura_de, leer_archivo
from electricos.extract.mapeo import cargar
from electricos.flujo import base, conocimiento, trabajos
from electricos.ingest.convertidor import LibreDwg

CUADROS = ("E-CUADROS", "E-DETALLES", "E-UNIFILAR", "E-BORRADOR", "E-TEXTOS-LUCES", "E-TEXTOS-TOMAS")
NOMBRES = {"E_TOMA": "BLOQUE12", "E_LUZ": "SPOT LED", "E_APAGADOR": "XT-1", "E_APAGADOR_3V": "XT-3", "E_TOMA_TV": "TOMA TV", "E_TELECOM": "RJ45",
           "E_TABLERO": "Tablero TA", "E_LUZ_PARED": "aplique", "E_TOMA_ALTA": "zeta"}
SIMBOLOGIA = (("BLOQUE12", "TOMACORRIENTE DOBLE CON POLO A TIERRA, 120 VCA, 15 AMP, A 0.30mts S.N.P.T."),
              ("XT-1", "INTERRUPTOR SENCILLO, 120 VCA, 15 AMP, A 1.20mts S.N.P.T."), ("XT-3", "INTERRUPTOR DE TRES VIAS, 120 VCA, 15 AMP, A 1.20mts S.N.P.T."))


def otra_oficina(origen, salida, simbologia=SIMBOLOGIA, laminas=False):
    """El mismo plano como lo entregaría otra oficina: otros nombres, sin datos ocultos y con su propia simbología."""
    doc = ezdxf.readfile(origen)
    msp = doc.modelspace()
    for a, b in NOMBRES.items():
        doc.blocks.rename_block(a, b)
    for e in list(msp):
        if e.dxf.layer in CUADROS:
            msp.delete_entity(e)
        elif e.dxftype() == "INSERT":
            e.dxf.name = NOMBRES.get(e.dxf.name, e.dxf.name)
            if e.dxf.layer.startswith("E-"):
                e.delete_all_attribs()
    for i, (bloque, texto) in enumerate(simbologia):
        msp.add_blockref(bloque, (-30, -0.6 * i), dxfattribs={"layer": "SIMBOLOGIA"})
        msp.add_text(texto, height=0.15, dxfattribs={"layer": "SIMBOLOGIA"}).set_placement((-29.3, -0.6 * i))
    if laminas:  # la planta de luces y la de tomacorrientes, una al lado de la otra
        for e in list(msp):
            if e.dxf.layer == "SIMBOLOGIA":
                continue
            otra = e.copy()
            otra.translate(60, 0, 0)
            de_tomas = e.dxf.layer in ("E-TOMAS", "E-EQUIPOS", "E-TELECOM")
            if not (e.dxf.layer.startswith("E-") and e.dxf.layer != "E-TABLERO" and not de_tomas):
                msp.add_entity(otra)
            if de_tomas:
                msp.delete_entity(e)
    doc.saveas(salida)
    return salida


@pytest.fixture(scope="module")
def electrico(casa, tmp_path_factory):  # noqa: F811
    """El plano eléctrico que entrega el programa."""
    ruta = tmp_path_factory.mktemp("electrico") / "e.dxf"
    escribir_electrico(casa[0], casa[1], "arq", ruta)
    return ruta, casa[1]


# --- Leer ---

def test_lee_lo_que_dibuja(electrico):
    lectura, p = leer_archivo(electrico[0], "archivo-1"), electrico[1]
    c, r = de_plano("x", lectura, {})
    assert Counter(d.tipo for d in c.final.dispositivos) == Counter(d.tipo for d in p.dispositivos)
    assert diferencia(c.propuesto, c.final) == 0 and r == {
        "cuartos": len(p.recintos), "dispositivos": len(p.dispositivos) + 1, "motivo": None, "circuitos_luz": sum(c.uso == "iluminacion" for c in p.circuitos)}
    assert all(a[1] == a[2] for f in cuentas([c]) for a in [(0, *f["toma"])] if f["toma"])
    assert {d.id for d in con_retoques(p, p, lectura, {}).dispositivos} == {d.id for d in p.dispositivos}
    assert diferencia(p, con_retoques(p, p, lectura, {})) == 0


def test_retoques_en_la_planta_de_tomacorrientes(electrico, tmp_path):
    """Lo movido y lo copiado en la planta de la derecha, y el tablero movido en una sola de las dos, quedan en su cuarto."""
    p, doc = electrico[1], ezdxf.readfile(electrico[0])
    f, msp = p.niveles[0].metros_por_unidad.valor, doc.modelspace()
    # Una con pared a los lados.
    solas = {d.id for d in p.dispositivos if d.recinto_id and d.tipo == "toma" and all(math.dist(d.posicion, x.posicion) > 1.2 for x in p.dispositivos if x.id != d.id)}
    toma = next(e for e in msp.query("INSERT[layer=='E-TOMAS']") if e.has_attrib("ID") and e.get_attrib_text("ID") in solas)
    d = next(d for d in p.dispositivos if d.id == toma.get_attrib_text("ID"))
    msp.add_entity(otra := toma.copy())
    g, r = math.radians(d.rotacion_grados), next(r for r in p.recintos if r.id == d.recinto_id)
    medio = Polygon(r.poligono).centroid  # hacia el lado donde sigue la pared
    m = math.copysign(0.4, (medio.x - d.posicion[0]) * math.cos(g) + (medio.y - d.posicion[1]) * math.sin(g))
    otra.translate(m * math.cos(g) / f, m * math.sin(g) / f, 0)
    [uno, dos] = [e for e in msp.query("INSERT[layer=='E-TABLERO']") if e.has_attrib("ID")]
    t = p.tableros[0]
    g = math.radians(t.rotacion_grados)
    dos.translate(0.2 * math.cos(g) / f, 0.2 * math.sin(g) / f, 0)
    doc.saveas(tmp_path / "r.dxf")
    q = con_retoques(p, p, leer_archivo(tmp_path / "r.dxf", "archivo-1"), {})
    [nueva] = [x for x in q.dispositivos if x.id not in {d.id for d in p.dispositivos}]
    assert nueva.nivel_id == d.nivel_id and nueva.recinto_id == d.recinto_id and math.dist(nueva.posicion, d.posicion) == pytest.approx(0.4, abs=0.05)
    assert len(q.dispositivos) == len(p.dispositivos) + 1 and len(q.tableros) == 1
    assert math.dist(q.tableros[0].posicion, t.posicion) == pytest.approx(0.2, abs=0.05)


@pytest.mark.parametrize("laminas", [False, True], ids=["una-lamina", "luces-y-tomas"])
def test_lee_el_plano_de_otra_oficina(electrico, tmp_path, laminas):
    lectura = leer_archivo(otra_oficina(electrico[0], tmp_path / "o.dxf", laminas=laminas), "archivo-1")
    formas = {f.clave: f for f in lectura.formas}
    assert [f.clave for f in lectura.formas if f.tipo is None] == ["zeta"] and formas["zeta"].trazo.startswith("M")
    assert (formas["spot led"].tipo, formas["xt-3"].tipo, formas["xt-3"].altura_m, formas["xt-3"].segun) == ("luz", "apagador-3v", 1.2, "simbología")
    sin_nombre = next(f for f in lectura.formas if f.clave.startswith("dibujo "))
    assert (sin_nombre.tipo, sin_nombre.altura_m) == ("toma", 0.3), "un bloque sin nombre útil se reconoce por la simbología"
    c, r = de_plano("x", lectura, {"zeta": "toma-alta"})
    p = electrico[1]
    assert r["cuartos"] == len(p.recintos), "la misma planta en dos láminas es una sola casa"
    assert Counter(d.tipo for d in c.final.dispositivos) == Counter(d.tipo for d in p.dispositivos)
    assert c.final.tableros[0].posicion and not c.vistos - {d.tipo for d in p.dispositivos} - {"tablero"}
    # Tres casas así enseñan la altura de sus apagadores.
    clave = {s.clave: s for s in sugerir([c, c, c], Criterios())}["altura:apagador"]
    assert clave.dato["valor"] == 1.2


def con_circuitos(origen, salida, p, cuantos, cuadro=None, rotulo="TA/ {}"):
    """Rótulos en la punta de una flecha, uno por circuito y cuarto, y el cuadro del tablero."""
    doc = ezdxf.readfile(origen)
    msp, f, (x0, y0) = doc.modelspace(), p.niveles[0].metros_por_unidad.valor, p.niveles[0].origen_archivo
    for e in list(msp.query("TEXT")):  # los que ya trae el plano generado también dicen TA
        if e.dxf.layer.startswith("E-CIRCUITOS"):
            msp.delete_entity(e)
    luces, tomas = [d for d in p.dispositivos if clase(d.tipo) == "luz"], [d for d in p.dispositivos if d.tipo == "toma"]
    for i, d in enumerate(luces + tomas):
        n = i % cuantos + 1 if i < len(luces) else cuantos + 1 + i % 2
        msp.add_text(rotulo.format(n), height=0.12, dxfattribs={"layer": "E-TEXTOS"}).set_placement((d.posicion[0] / f + x0 + 0.25, d.posicion[1] / f + y0 + 0.2))
    for i in range(cuadro or 0):
        for x, texto in ((40, str(i + 1)), (41, "ILUMINACION INTERIOR"), (46, "1200"), (48, "15 A")):
            msp.add_text(texto, height=0.15).set_placement((x, -0.4 * i))
    msp.add_text("ILUMINACION DE EMERGENCIA", height=0.15).set_placement((41, -9))
    doc.saveas(salida)
    return leer_archivo(salida, "archivo-1")


@pytest.mark.parametrize("cuadro, rotulo, leidos", [(None, "TA/ {}", 3), (3, "C-{}", 3), (2, "TA/ {}", None), (3, "{}", 3)],
                         ids=["rotulos", "coinciden", "se-contradicen", "solo-el-cuadro"])
def test_lee_los_circuitos_de_luces(electrico, tmp_path, cuadro, rotulo, leidos):
    lectura = con_circuitos(otra_oficina(electrico[0], tmp_path / "o.dxf"), tmp_path / "c.dxf", electrico[1], 3, cuadro, rotulo)
    c, r = de_plano("x", lectura, {"zeta": "toma-alta"})
    assert c.circuitos_luz == r["circuitos_luz"] == leidos
    s = {s.clave: s for s in sugerir([c, c, c], Criterios())}.get("circuitos")
    luces = sum(clase(d.tipo) == "luz" for d in c.final.dispositivos)
    assert (s and s.dato["valor"]) == (leidos and max(4, round(luces / leidos)))


def test_un_numero_suelto_no_es_un_circuito():
    from electricos.extract.electrico import _rotulo
    assert {t: _rotulo(t) for t in ("TA/ 1", "TSC/ 2-4", "T1-C3", "C-1", "CTO. 12", "12", "A-1", "C5/8", "V-3", "N.P.T. 0.15")} == {
        "TA/ 1": "TA/1", "TSC/ 2-4": "TSC/2", "T1-C3": "T1/3", "C-1": "1", "CTO. 12": "12", "12": None, "A-1": None, "C5/8": "C5/8", "V-3": None, "N.P.T. 0.15": None}


def test_lo_que_no_se_dibuja_no_se_aprende_a_quitar(electrico, tmp_path):
    doc = ezdxf.readfile(electrico[0])
    for e in list(doc.modelspace().query("INSERT")):
        if e.dxf.name == "E_TOMA_TV":
            doc.modelspace().delete_entity(e)
    doc.saveas(tmp_path / "sin.dxf")
    c, _ = de_plano("x", leer_archivo(tmp_path / "sin.dxf", "archivo-1"), {})
    assert not [s for s in sugerir([c, c, c], Criterios()) if s.clave.startswith("quitar")]


def test_planos_que_no_alcanzan(planta_dxf):  # noqa: F811
    c, r = de_plano("x", leer_archivo(planta_dxf[1], "archivo-1"), {})
    assert c is None and r["motivo"] == "sin-simbolos" and r["cuartos"] >= 3


def test_laminas_en_un_bloque_al_doble_y_sin_nombres(casa, tmp_path):  # noqa: F811
    lamina_en_bloque(*casa).saveas(tmp_path / "l.dxf")
    lectura, p = leer_archivo(tmp_path / "l.dxf", "archivo-1"), casa[1]
    assert {n.metros_por_unidad.valor for n in lectura.planta.niveles} == {0.5}, "las puertas dicen que está al doble"
    c, r = de_plano("x", lectura, {})
    assert r["motivo"] is None and "parcial" not in r and r["cuartos"] >= 2
    puestos, dibujados = (Counter(d.tipo for d in x.dispositivos) for x in (c.final, p))
    # Los de los cuartos abiertos (la terraza, la cochera) no tienen dónde ir si nadie dijo que son cuartos.
    assert puestos["luz"] >= 0.85 * dibujados["luz"] and puestos["toma"] >= 0.7 * dibujados["toma"] and puestos["apagador"] == dibujados["apagador"]
    assert {d.altura_m.valor for d in c.final.dispositivos if d.tipo == "toma"} == {0.4}
    deducidos = [x.tipo for x in lectura.planta.recintos if x.tipo.valor]
    assert deducidos and all(t.estado == "revisar" for t in deducidos)
    assert "bano" in {t.valor for t in deducidos} and {t.valor for t in deducidos} <= {x.tipo.valor for x in p.recintos}


def test_sin_cuartos_se_aprenden_las_alturas(electrico, tmp_path):
    doc = ezdxf.readfile(otra_oficina(electrico[0], tmp_path / "o.dxf"))
    for e in list(doc.modelspace()):
        if e.dxf.layer != "SIMBOLOGIA" and not e.dxf.layer.startswith("E-"):
            doc.modelspace().delete_entity(e)
    doc.saveas(tmp_path / "s.dxf")
    c, r = de_plano("x", leer_archivo(tmp_path / "s.dxf", "archivo-1"), {})
    assert (r["motivo"], r["parcial"], c.alturas["apagador"]) == (None, "sin-cuartos", 1.2)
    [s] = [s for s in sugerir([c, c, c], Criterios()) if s.clave == "altura:apagador"]
    assert s.dato["valor"] == 1.2 and s.despues < s.antes and cuentas([c]) == []


def test_nombres_y_alturas():
    m = cargar()
    esperado = {
        "TOMACORRIENTE DOBLE CON POLO A TIERRA, 120 VCA, CON PROTECCION CONTRA FALLA A TIERRA": "toma", "LUMINARIA DE PARED TIPO LED, 15 W": "luz-pared",
        "SALIDA ESPECIAL PARA COCINA, 240 VCA, 50 AMP": "salida-equipo", "SALIDA PARA TELECOMUNICACIONES (VOZ o DATOS)": "telecom",
        "TABLERO DE DISTRIBUCION ELECTRICA": "tablero", "MEDIDOR DE ENERGIA ELECTRICA, 240V": "medidor", "LAMPARA DE EMERGENCIA": "ninguno",
        "DETECTOR INTELIGENTE DE HUMO": "detector-humo", "SENSOR DE HUMO": "detector-humo", "SENSOR DE CONTACTO MAGNETICO": "ninguno", "S3": "apagador-3v", "TOMA INTEMPERIE WP": "toma-exterior", "SILLA": None, "ESCRITORIO": None}
    assert {k: m.simbolo(k) for k in esperado} == esperado
    assert [altura_de(t) for t in ("A 0.30mts S.N.P.T.", "h=1,10 m", "a 30 cm", "ALTURA A DEFINIR", "120 VCA, 15 AMP")] == [0.3, 1.1, 0.3, None, None]
    assert m.capa_electrica("E-LUCES") and m.capa_electrica("Tomacorrientes") and not m.capa_electrica("E-MUROS") and not m.capa_electrica("MOBILIARIO")


# --- Servidor ---

@pytest.fixture
def equipo(web):  # noqa: F811
    return web.get("/api/yo").json()["equipos"][0]["id"]


def test_subir_planos_sin_proyecto(web, cfg, equipo, electrico, tmp_path):  # noqa: F811
    ruta = f"/api/equipos/{equipo}/conocimiento"
    assert web.get(ruta).json()["planos"] == []
    datos = otra_oficina(electrico[0], tmp_path / "o.dxf").read_bytes()
    mandar = lambda nombre, d: web.post(f"{ruta}/archivos", files={"archivo": (nombre, d)})  # noqa: E731
    ids = [mandar(f"casa {i}.dxf", datos.replace(b"SIMBOLOGIA", b"SIMBOLOGI%d" % i)).json()["id"] for i in range(3)]
    assert mandar("otra vez.dxf", datos.replace(b"SIMBOLOGIA", b"SIMBOLOGI0")).status_code == 409
    assert mandar("x.pdf", b"%PDF-1.7").status_code == 415
    assert web.get(ruta).json()["planos"][0]["estado"] == "pendiente"
    procesar(cfg)
    assert web.get(f"/api/proyectos?equipo={equipo}").json() == [], "no crean proyectos"

    v = web.get(ruta).json()
    n = len(electrico[1].recintos)
    assert [(p["cuartos"], p["motivo"], p["desconocidos"], p["usar"]) for p in v["planos"]] == [(n, None, 1, True)] * 3 and v["casas"] == 3
    [falta] = v["desconocidos"]
    assert (falta["clave"], falta["planos"]) == ("zeta", 3) and falta["veces"] % 3 == 0
    antes = v["planos"][0]["dispositivos"]
    assert web.put(f"{ruta}/simbolos", json={"clave": "zeta", "tipo": "nave"}).status_code == 400
    assert web.put(f"{ruta}/simbolos", json={"clave": "zeta", "tipo": "toma-alta"}).status_code == 200
    v = web.get(ruta).json()
    assert v["desconocidos"] == [] and v["planos"][0]["dispositivos"] == antes + falta["veces"] // 3 and v["dichos"] == [{"clave": "zeta", "tipo": "toma-alta"}]

    aprendido = f"/api/equipos/{equipo}/aprendizaje"
    s = next(s for s in web.get(aprendido).json()["sugerencias"] if s.get("tipo") == "apagador")
    assert (s["que"], s["valor"], s["veces"], s["de"]) == ("altura", 1.2, 3, 3)
    assert web.patch(f"{ruta}/archivos/{ids[0]}", json={"usar": False}).status_code == 200
    v = web.get(ruta).json()
    assert v["casas"] == 2 and web.get(aprendido).json()["sugerencias"] == [], "con dos casas no hay costumbre"
    assert web.patch(f"{ruta}/archivos/{ids[0]}", json={"usar": True}).status_code == 200
    s = next(s for s in web.get(aprendido).json()["sugerencias"] if s.get("tipo") == "apagador")
    assert web.post(aprendido, json={"accion": "adoptar", "huella": s["huella"]}).status_code == 201
    assert not [s for s in web.get(aprendido).json()["sugerencias"] if s.get("tipo") == "apagador"]


def test_lo_leido_con_un_lector_anterior_se_vuelve_a_leer(web, cfg, equipo, electrico):  # noqa: F811
    ruta = f"/api/equipos/{equipo}/conocimiento"
    web.post(f"{ruta}/archivos", files={"archivo": ("casa.dxf", electrico[0].read_bytes())})
    procesar(cfg)
    leer = lambda: len(filas(cfg, "SELECT 1 FROM trabajos WHERE tipo = 'leer'"))  # noqa: E731

    def arrancar():
        with base.conectar(cfg.base_datos) as con:
            trabajos.completar(con)
    arrancar()
    assert leer() == 1, "ya está al día"
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE lecturas SET resultado = (resultado::jsonb - 'version')::text")
    arrancar()
    arrancar()
    assert leer() == 2
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE trabajos SET estado = 'fallido' WHERE estado = 'pendiente'")
    arrancar()
    assert leer() == 2, "si falla no se repite en cada arranque"


@pytest.mark.skipif(not LibreDwg().disponible(), reason="falta Node o convertidor/node_modules")
def test_un_dwg_que_esperaba_se_abre_solo(web, cfg, equipo, monkeypatch):  # noqa: F811
    p = crear(web)
    a = web.post(f"/api/proyectos/{p}/archivos", data={"rol": "arquitectonico"}, files={"archivo": ("casa.dwg", dwg())}).json()["id"]
    with monkeypatch.context() as m:
        m.setenv("ELECTRICOS_CONVERTIDOR", "/no-existe")
        procesar(cfg)
        with base.conectar(cfg.base_datos) as con:
            trabajos.completar(con)
        assert not trabajos.procesar_uno(cfg), "sin convertidor no se insiste"
    assert web.get(f"/api/archivos/{a}/diagnostico").json()["estado"] == "necesita_dxf"
    with base.conectar(cfg.base_datos) as con:
        trabajos.completar(con)
    procesar(cfg)
    assert web.get(f"/api/archivos/{a}/diagnostico").json()["estado"] == "leido"
    assert len(web.get(f"/api/proyectos/{p}/recintos").json()["recintos"]) == 5


def test_un_reservado_no_se_lee(web, cfg, equipo, electrico):  # noqa: F811
    p = crear(web, "reservado")
    assert web.post(f"/api/proyectos/{p}/archivos", data={"rol": "electrico_historico"}, files={"archivo": ("e.dxf", electrico[0].read_bytes())}).status_code == 201
    procesar(cfg)
    assert filas(cfg, "SELECT 1 FROM trabajos") == [] and web.get(f"/api/equipos/{equipo}/conocimiento").json()["planos"] == []


def test_entregar_cierra_y_reabrir_abre(web, cfg, equipo, planta_dxf, tmp_path):  # noqa: F811
    ruta = f"/api/equipos/{equipo}/conocimiento"
    p = crear(web)
    assert web.post(f"/api/proyectos/{p}/entrega", json={}).status_code == 400, "sin instalación aprobada no hay qué entregar"
    p = aprobar_casa(web, cfg, planta_dxf[1].read_bytes(), 1.05, entregar=False)
    r = f"/api/proyectos/{p}"
    assert web.get(r).json()["entrega"] is None and web.get(ruta).json()["planos"] == []
    assert web.delete(f"{r}/entrega").status_code == 400
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE miembros SET rol = 'miembro'")
    assert web.post(f"{r}/entrega", json={}).status_code == 403
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE miembros SET rol = 'admin'")

    paso = lambda: web.get(f"/api/proyectos?equipo={equipo}").json()[0]["paso"]  # noqa: E731
    procesar(cfg)
    assert paso() == "entregar"

    # Lo retocaron en AutoCAD: movieron el primer tomacorriente, quitaron un televisor y copiaron una luz.
    procesar(cfg)
    a = web.get(r).json()["diseno"]["planos"][0]["id"]
    doc = ezdxf.read(io.StringIO(web.get(f"/api/archivos/{a}/electrico").text))
    msp = doc.modelspace()
    [tv, *_], [luz, *_] = ([e for e in msp.query("INSERT") if e.dxf.name == n and e.has_attrib("ID")] for n in ("E_TOMA_TV", "E_LUZ"))
    id_tv = tv.get_attrib_text("ID")
    msp.delete_entity(tv)
    otra = luz.copy()
    msp.add_entity(otra)
    otra.translate(0.9, 0, 0)
    doc.saveas(tmp_path / "final.dxf")
    final = web.post(f"{r}/archivos", data={"rol": "entregado"}, files={"archivo": ("final.dxf", (tmp_path / "final.dxf").read_bytes())})
    assert final.status_code == 201
    assert web.post(f"{r}/entrega", json={"archivo": a}).status_code == 400, "el arquitectónico no es un plano final"
    assert web.post(f"{r}/entrega", json={"archivo": final.json()["id"]}).status_code == 201
    procesar(cfg)
    assert web.get(r).json()["entrega"]["archivo"] == "final.dxf" and paso() == "entregado"
    [f] = web.get(ruta).json()["planos"]
    antes = len(web.get(f"{r}/diseno").json()["dispositivos"])
    assert (f["tipo"], f["retoques"], f["dispositivos"], f["usar"]) == ("entregado", True, antes, True), "uno menos y uno más"
    with base.conectar(cfg.base_datos) as con:
        [c], _ = conocimiento.casas(con, equipo)
    assert id_tv not in {d.id for d in c.final.dispositivos} and sum(d.tipo == "luz" for d in c.final.dispositivos) == sum(d.tipo == "luz" for d in c.propuesto.dispositivos) + 1
    assert {d.altura_m.valor for d in c.final.dispositivos if d.tipo == "apagador"} == {1.05}, "conserva lo corregido en la web"

    # Cerrado: nada lo cambia.
    d = web.get(f"{r}/diseno").json()
    for metodo, camino, cuerpo in (("PUT", "recintos", {}), ("PUT", "requisitos", {}), ("PUT", "diseno", {}), ("POST", "diseno/propuesta", {"base": d["numero"]}),
                                   ("POST", "aprobaciones", {"sha256": d["sha256"], "clave": CLAVE, "etapa": "diseno"}), ("POST", "entrega", {})):
        assert web.request(metodo, f"{r}/{camino}", json=cuerpo).status_code == 409, camino
    assert web.post(f"/api/archivos/{a}/reconocimiento", json={}).status_code == 409
    assert web.patch(f"{ruta}/entregas/{f['id']}", json={"usar": False}).status_code == 200
    assert web.get(ruta).json()["casas"] == 0

    assert web.delete(f"{r}/entrega").status_code == 200
    assert web.get(ruta).json()["planos"] == [] and web.get(r).json()["entrega"] is None
    assert web.post(f"{r}/diseno/propuesta", json={"base": d["numero"]}).status_code == 201
    acciones = {f["accion"] for f in filas(cfg, "SELECT accion FROM auditoria")}
    assert {"proyecto_entregado", "proyecto_reabierto", "conocimiento_usar"} <= acciones


def test_la_caja_de_una_llegada_no_es_el_tablero():
    """«TA/ 5» va en un recuadro: aunque quede más cerca del nombre, el tablero es la otra caja."""
    from electricos.extract.mapeo import cargar
    from electricos.extract.sueltos import juntar_simbolos
    doc = ezdxf.new()
    doc.layers.add("ELECTRICO")
    msp, capa = doc.modelspace(), {"layer": "ELECTRICO"}
    for texto, x, y, w, h in (("TA/ 5", 0.0, 0.0, 0.7, 0.2), (None, 0.0, 0.8, 0.5, 0.3)):
        msp.add_lwpolyline([(x - w / 2, y - h / 2), (x + w / 2, y - h / 2), (x + w / 2, y + h / 2), (x - w / 2, y + h / 2)], close=True, dxfattribs=capa)
        if texto:
            msp.add_text(texto, height=0.13, dxfattribs=capa).set_placement((x, y), align=TextEntityAlignment.MIDDLE_CENTER)
    msp.add_text("TA", height=0.2, dxfattribs=capa).set_placement((0, 0.35), align=TextEntityAlignment.MIDDLE_CENTER)
    juntar_simbolos(doc, 1.0, cargar())
    [t] = [e for e in msp.query("INSERT") if e.dxf.name == "TABLERO SUELTO"]
    assert (t.dxf.insert.x, t.dxf.insert.y) == pytest.approx((0, 0.8))
