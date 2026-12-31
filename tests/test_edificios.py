"""Edificios pequeños: reconocer los apartamentos, resolver cada uno, el conjunto y lo que se dibuja."""
import io
from types import SimpleNamespace

import ezdxf
import pytest
import sinteticos
from ezdxf import bbox
from conftest import PLANTAS, RAIZ, generar_planta
from docx import Document
from test_diseno import Dato, Equipo, Positivo, Tension, campos_de_plano, envio
from test_recintos import aprobar, cambios, procesar
from test_requisitos import datos
from test_servidor import CLAVE, anonimo, cfg, crear, subir, web  # noqa: F401

from electricos import unidades
from electricos.calc.motor import Motor
from electricos.diseno import cuadros
from electricos.diseno.asentar import asentar
from electricos.diseno.cambios import Operacion, aplicar
from electricos.diseno.edificio import iguales
from electricos.diseno.plano import agregar_electrico
from electricos.diseno.propuesta import copiar_a_iguales, proponer, repartir_luces
from electricos.diseno.revisar import revisar
from electricos.flujo import revisiones
from electricos.flujo.calculo import de_proyecto
from electricos.memoria import escribir
from electricos.modelo import Proyecto


@pytest.fixture(scope="module")
def ruta(tmp_path_factory):
    """Dos plantas de dos apartamentos reflejados, con pasillo y gradas."""
    una = generar_planta(RAIZ / "tests/edificios/dos_apartamentos.json", tmp_path_factory.mktemp("edificio"))[1]
    doc = ezdxf.readfile(una)
    sinteticos.dos_plantas(doc)
    doc.saveas(una)
    return una


@pytest.fixture(scope="module")
def edificio(ruta):
    campos = campos_de_plano(ruta)
    revisiones.reconocer_unidades(campos)
    return ruta, Proyecto(**proponer(campos))


def por_unidad(p):
    return {u: sorted(r.tipo.valor for r in p.recintos if r.unidad.valor == u) for u in (*unidades.apartamentos(p.recintos), unidades.COMUN)}


def test_reconoce_los_apartamentos(edificio):
    p = edificio[1]
    grupos = por_unidad(p)
    assert list(grupos) == ["A", "B", "C", "D", "SC"]
    assert {tuple(grupos[u]) for u in "ABCD"} == {("bano", "cocina", "dormitorio", "dormitorio", "sala-comedor")}
    assert grupos["SC"] == ["gradas", "gradas", "pasillo", "pasillo"]
    assert iguales(p) == [["A", "B", "C", "D"]]


def test_una_casa_con_dos_cocinas_sigue_siendo_una(tmp_path):
    for planta in PLANTAS:
        campos = campos_de_plano(generar_planta(planta, tmp_path)[1])
        cuarto = next(r for r in campos["recintos"] if r.tipo.valor == "dormitorio")
        campos["recintos"].append(cuarto.model_copy(update={"id": "otra", "tipo": cuarto.tipo.model_copy(update={"valor": "cocina"})}))
        revisiones.reconocer_unidades(campos)
        assert all(r.unidad.valor is None for r in campos["recintos"])


def test_cada_apartamento_con_lo_suyo(edificio):
    p = edificio[1]
    assert [(t.id, t.alimentado_por) for t in p.tableros] == [("PM", None), *((t, "PM") for t in ("TA", "TB", "TC", "TD", "TSC"))]
    cuartos = {r.id: r.unidad.valor for r in p.recintos}
    for d in p.dispositivos:
        if d.circuito_id and d.recinto_id:
            assert unidades.de_circuito(d.circuito_id) == cuartos[d.recinto_id], d.id
    assert not [h for h in revisar(p) if h["bloquea"]]
    assert [h["codigo"] for h in revisar(p)].count("lavanderia") == 1, "lo mismo en cada apartamento se dice una vez"
    assert any(d.tipo == "luz-emergencia" for d in p.dispositivos)
    tablas = [[f[2:] for f in cuadros.de_circuitos(p, p.requisitos.condiciones, t)] for t in p.tableros[1:5]]
    sin_largo = [[[x for k, x in enumerate(f) if k not in (11, 12)] for f in t] for t in tablas]
    assert all(t == sin_largo[0] for t in sin_largo), "los apartamentos iguales llevan el mismo tablero"
    assert not any(p.resultados.circuitos[c.id].falla_arco.valor for c in p.circuitos if unidades.de_circuito(c.id) == "SC")


def test_demanda_del_conjunto(edificio):
    p = edificio[1]
    r = p.resultados.tableros
    pm, partes = r["PM"], [r[t.id].demanda_w.valor for t in p.tableros[1:]]
    # Cuatro cocinas de 8 kW cuentan 17 kW; cuatro calentadores, el 75 %; lo común va completo.
    generales = sum(c.carga_w.valor for c in p.circuitos if c.uso in ("iluminacion", "general", "tomas-cocina", "lavanderia") and unidades.de_circuito(c.id) != "SC")
    resto = pm.demanda_w.valor - 17_000 - 4 * 6000 * 0.75 - r["TSC"].demanda_w.valor
    assert resto == pytest.approx(3000 + (generales - 3000) * 0.35 + 4 * 100, abs=1)
    assert pm.demanda_w.valor < sum(partes)
    assert pm.interruptor_a.valor >= pm.corriente_a.valor and all(r[t.id].interruptor_a.valor == 100 for t in p.tableros[1:])
    m = Motor(p.requisitos.servicio, p.requisitos.condiciones)
    fases = m.cruces(p.circuitos, m.demanda(p.circuitos)[0])[1]
    assert abs(fases["A"] - fases["B"]) < 0.05 * pm.demanda_w.valor
    assert [x["id"] for x in de_proyecto(p)["tableros"]] == [t.id for t in p.tableros]


def test_copiar_a_los_iguales(edificio):
    p = edificio[1]
    campos = revisiones.campos_de(p)
    una = next(d for d in p.dispositivos if d.tipo == "luz" and d.circuito_id == "CB1")
    campos["dispositivos"] = [d for d in campos["dispositivos"] if d.id != una.id]
    nuevos, puestos = copiar_a_iguales(campos, "B")
    q = Proyecto(**nuevos)
    assert puestos == ["A", "C", "D"]
    cuantas = {u: sum(d.circuito_id == f"C{u}1" for d in q.dispositivos) for u in "ABCD"}
    assert len(set(cuantas.values())) == 1 and cuantas["A"] == sum(d.circuito_id == "CA1" for d in p.dispositivos) - 1
    assert len({d.id for d in q.dispositivos}) == len(q.dispositivos)
    assert not [h for h in revisar(q) if h["bloquea"] and h["codigo"] != "sin-luz"]


def test_repartir_luces_de_un_apartamento(edificio):
    p = edificio[1]
    q = Proyecto(**repartir_luces(revisiones.campos_de(p), p.niveles[0].id, 2, "B"))
    luces = {u: sum(c.uso == "iluminacion" and unidades.de_circuito(c.id) == u for c in q.circuitos) for u in "AB"}
    assert luces == {"A": 1, "B": 2}


def test_un_dispositivo_en_el_circuito_del_vecino(edificio):
    p = edificio[1]
    campos = revisiones.campos_de(p)
    i = next(i for i, d in enumerate(p.dispositivos) if d.circuito_id == "CA2")
    campos["dispositivos"] = [d.model_copy(update={"circuito_id": "CB2"}) if j == i else d for j, d in enumerate(p.dispositivos)]
    assert any(h["codigo"] == "otro-apartamento" and h["bloquea"] for h in revisar(SimpleNamespace(**campos)))


def test_el_asistente_respeta_el_apartamento(edificio):
    p = edificio[1]
    toma = next(d for d in p.dispositivos if d.circuito_id == "CB2")
    estado, errores = aplicar(p, [Operacion.model_validate({"accion": "agregar", "tipo": "toma", "posicion": toma.posicion, "nivel_id": toma.nivel_id})])
    assert not errores
    antes = {d.id for d in p.dispositivos}
    [nueva] = [d for d in estado["dispositivos"] if d["id"] not in antes]
    assert unidades.de_circuito(nueva["circuito_id"]) == "B"


def test_equipo_de_un_solo_apartamento(ruta):
    campos = campos_de_plano(ruta)
    revisiones.reconocer_unidades(campos)
    cuarto = next(r for r in campos["recintos"] if r.unidad.valor == "C" and r.tipo.valor == "dormitorio")
    dato = lambda t, v: Dato[t](valor=v, estado="confirmado", origen="persona")  # noqa: E731
    equipos = [Equipo(id=i, tipo=t, recinto_id=r, carga_w=dato(Positivo, w), volts=dato(Tension, 240), con_neutro=dato(bool, False))
               for i, t, r, w in (("aire", "aire-acondicionado", cuarto.id, 2000), ("porton", "porton", None, 800))]
    campos["requisitos"] = campos["requisitos"].model_copy(update={"equipos": equipos})
    p = Proyecto(**proponer(campos))
    de = {c.equipo_id: unidades.de_circuito(c.id) for c in p.circuitos if c.equipo_id}
    assert de == {"aire": "C", "porton": "SC"}
    assert sum(c.uso == "climatizacion" for c in p.circuitos) <= 1
    assert [t.id for g in cuadros.grupos(p, p.requisitos.condiciones) for t in g if len(g) > 1] == ["TA", "TB", "TD"]


@pytest.fixture(scope="module")
def dibujado(edificio):
    ruta, p = edificio
    doc = ezdxf.readfile(ruta)
    agregar_electrico(doc, p, "arq")
    return doc, p


def test_laminas(dibujado):
    doc, p = dibujado
    nombres = [n for n in doc.layouts.names() if n[0] == "E"]
    assert len(nombres) == 7 and any("MEDIDORES" in n for n in nombres) and any("TABLEROS TA" in n for n in nombres)
    textos = [t.dxf.text for t in doc.modelspace().query("TEXT")]
    assert sum(t.startswith("TABLEROS TA, TB, TC Y TD, 120") for t in textos) == 1, "un solo cuadro para los iguales"
    assert "DIAGRAMA UNIFILAR GENERAL" in textos and sum(t == "M" for t in textos) == 6, "cinco medidores en el unifilar y el detalle"
    assert not doc.audit().errors


def test_todo_cabe_en_su_lamina(dibujado):
    """Lo escrito en los cuadros y diagramas queda dentro de alguna ventana."""
    doc, _ = dibujado
    ventanas = []
    for n in doc.layouts.names():
        for v in doc.layouts.get(n).query("VIEWPORT") if n[0] == "E" else ():
            x, y, h = v.dxf.view_center_point.x, v.dxf.view_center_point.y, v.dxf.view_height
            w = h * v.dxf.width / v.dxf.height
            ventanas.append((x - w / 2, y - h / 2, x + w / 2, y + h / 2))
    for t in doc.modelspace().query("TEXT[layer=='E-UNIFILAR' | layer=='E-CUADROS' | layer=='E-DETALLES']"):
        if not t.dxf.text.strip():
            continue
        c = bbox.extents([t], fast=True)
        assert any(a <= c.extmin.x and b <= c.extmin.y and c.extmax.x <= x and c.extmax.y <= y for a, b, x, y in ventanas), t.dxf.text


def test_memoria(edificio):
    archivo = io.BytesIO()
    escribir(edificio[1], archivo, "Edificio")
    doc = Document(archivo)
    texto = "\n".join([q.text for q in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
    assert "Edificio de 4 apartamentos" in texto and "Tableros iguales TA, TB, TC y TD" in texto
    assert "4 cocinas eléctricas juntas" in texto and "CA1" in texto and "CB1" not in texto


def test_cambiar_los_apartamentos_quita_el_diseno(edificio):
    campos = revisiones.campos_de(edificio[1])
    campos["recintos"] = [r.model_copy(update={"unidad": revisiones.UNA_VIVIENDA}) for r in campos["recintos"]]
    r = asentar(campos)
    assert not r["tableros"] and not r["dispositivos"]


def test_de_la_subida_al_plano(web, cfg, ruta):  # noqa: F811
    p = crear(web)
    a = subir(web, p, ruta.read_bytes()).json()["id"]
    procesar(cfg)
    base = f"/api/proyectos/{p}"
    r = web.get(f"{base}/recintos").json()
    assert {x["unidad"]["valor"] for x in r["recintos"]} == {"A", "B", "C", "D", "SC"}

    # La persona manda: un cuarto sin apartamento no deja aprobar, y corregirlo no se pierde al guardar otra cosa.
    c = cambios(r)
    for x, y in zip(c["recintos"], r["recintos"], strict=True):
        x["unidad"] = y["unidad"]["valor"]
    cual = next(x for x in c["recintos"] if x["unidad"] == "SC")
    cual["unidad"] = None
    web.put(f"{base}/recintos", json=c)
    r = web.get(f"{base}/recintos").json()
    assert "sin_unidad" in {x["codigo"] for x in r["pendientes"]}
    cual["unidad"] = "SC"
    web.put(f"{base}/recintos", json={**c, "base": r["numero"]})
    r = web.get(f"{base}/recintos").json()
    assert not r["pendientes"] and aprobar(web, p, r["sha256"]).status_code == 201
    procesar(cfg)

    d = web.get(f"{base}/diseno").json()
    assert [u["id"] for u in d["unidades"]] == ["A", "B", "C", "D", "SC"] and d["unidades"][0]["iguales"] == ["B", "C", "D"]
    e = envio(d)
    e["tableros"] = [t for t in e["tableros"] if t["id"] != "PM"]
    assert web.put(f"{base}/diseno", json=e).json() == {"numero": d["numero"]}, "sin cambios no hay revisión nueva"
    e["dispositivos"].append({"id": "m1", "nivel_id": d["niveles"][0]["id"], "tipo": "medidor", "posicion": [7, 0], "rotacion_grados": 0, "altura_m": 1.4,
                              "circuito_id": None, "controla": []})
    web.put(f"{base}/diseno", json=e)
    d = web.get(f"{base}/diseno").json()
    largos = {t["id"]: t["longitud_alimentador_m"]["valor"] for t in d["tableros"]}
    assert largos["PM"] is None and all(v > 0 for k, v in largos.items() if k != "PM")
    assert largos["TC"] > largos["TA"]
    assert web.post(f"{base}/diseno/copiar", json={"base": d["numero"], "unidad": "Z"}).status_code == 400
    assert web.post(f"{base}/diseno/luces", json={"base": d["numero"], "nivel_id": d["niveles"][0]["id"], "circuitos": 2}).status_code == 400
    assert web.post(f"{base}/diseno/copiar", json={"base": d["numero"], "unidad": "A"}).status_code == 201
    d = web.get(f"{base}/diseno").json()
    assert web.post(f"{base}/aprobaciones", json={"sha256": d["sha256"], "clave": CLAVE, "etapa": "diseno"}).status_code == 201
    procesar(cfg)
    assert web.get(f"/api/archivos/{a}/electrico").status_code == 200
    assert web.get(f"{base}/memoria").status_code == 200
    assert web.put(f"{base}/requisitos", json=datos(d["numero"])).status_code < 300


def test_como_se_escribe_un_tablero():
    """Los de una casa son TA y TB, como en los planos de la oficina; los de un edificio no cambian."""
    assert [unidades.rotulo(i) for i in ("T1", "T2", "T26", "T27", "TA", "TA2", "TSC", "PM", "C1")] == ["TA", "TB", "TZ", "T27", "TA", "TA2", "TSC", "PM", "C1"]
