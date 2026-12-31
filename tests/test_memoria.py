"""La memoria de cálculo y la ubicación: conversión, lámina, Word, permisos y regeneración."""
import io
import json
import math
import re

import ezdxf
import pytest
from docx import Document
from pydantic import ValidationError
from test_diseno import campos_de_plano, casa, envio  # noqa: F401
from test_recintos import leido, procesar  # noqa: F401
from test_requisitos import listo  # noqa: F401
from test_servidor import CLAVE, anonimo, cfg, crear, filas, subir, web  # noqa: F401

from electricos.calc.base import con_supuestos
from electricos.calc.motor import Motor
from electricos.cli import main
from electricos.diseno.asentar import asentar
from electricos.diseno.croquis import LADO, escala
from electricos.diseno.cuadros import REVISAR
from electricos.diseno.plano import escribir_electrico
from electricos.extract.control import MARCA
from electricos.flujo import base, trabajos
from electricos.flujo.revisiones import campos_de
from electricos.memoria import Desfasada, escribir
from electricos.modelo import Dato, Positivo, Proyecto
from electricos.ubicacion import CoordenadaInvalida, Referencia, Ubicacion, Via, a_crtm05, leer_coordenadas

LUGAR = Ubicacion(provincia="San José", canton="Cantón de prueba", coordenadas="9.9333, -84.0833", lote=[(-10, -10), (10, -10), (10, 12), (-10, 12)],
                  vias=[Via(nombre="Calle 5", puntos=[(-150, 20), (150, 20)])], referencias=[Referencia(nombre="Escuela", punto=(60, 60))])


# --- Coordenadas ---


def test_crtm05():
    """El meridiano central da exactamente el falso este; lo demás se comparó con PROJ (menos de 0,001 mm)."""
    assert a_crtm05(0, -84) == pytest.approx((500_000, 0), abs=1e-6)
    este, norte = a_crtm05(9.9333, -84.0833)
    assert (este, norte) == pytest.approx((490_866.10, 1_098_368.61), abs=0.02)
    assert a_crtm05(9.9333, -83.9167)[0] == pytest.approx(1_000_000 - este, abs=0.01), "es simétrica"


@pytest.mark.parametrize("texto", ["9.9333, -84.0833", "9,9333 -84,0833", "9°55'59.88\"N 84°04'59.88\"W", "CRTM05 E 490866.10 N 1098368.61",
                                   "https://www.google.com/maps/place/X/@9.9,-84.1,17z/data=!3d9.9333!4d-84.0833"])
def test_formas_de_escribirlas(texto):
    assert leer_coordenadas(texto) == pytest.approx((490_866.10, 1_098_368.61), abs=0.5)


@pytest.mark.parametrize("texto", ["hola", "9.9333", "40.4168, -3.7038", "https://maps.app.goo.gl/abc", "https://www.google.com/maps/@9.9333,-84.0833,17z"])
def test_coordenadas_que_no_sirven(texto):
    with pytest.raises(CoordenadaInvalida):
        leer_coordenadas(texto)


# --- Cálculo ---


def test_cortocircuito_nunca_queda_corto(casa):  # noqa: F811
    """La simplificación da siempre más que la impedancia compleja, con cualquier ángulo de la fuente."""
    _, p = casa
    c, _ = con_supuestos(p.requisitos.condiciones)
    m = Motor(p.requisitos.servicio, c)
    assert m.cortocircuito(10_000, 0) == pytest.approx(10_000)
    r = m.ohmios_en_frio(m.acometida, "4", 20)
    assert 0 < r < 2 * 20 * 1.05e-3, "menos que a 75 °C"
    for grados in range(0, 91, 5):
        z = 240 / 10_000 * complex(math.cos(math.radians(grados)), math.sin(math.radians(grados)))
        assert m.cortocircuito(10_000, r) >= 240 / abs(z + r) - 1e-6


# --- Memoria ---


def leer(p, **k):
    escribir(p, f := io.BytesIO(), "Casa de prueba", **k)
    f.seek(0)
    d = Document(f)
    return d, [[[c.text for c in r.cells] for r in t.rows] for t in d.tables], "\n".join(x.text for x in d.paragraphs)


def test_memoria_y_json_coinciden(casa):  # noqa: F811
    _, p = casa
    d, tablas, texto = leer(p, u=LUGAR)
    assert MARCA in d.sections[0].header.paragraphs[0].text
    for seccion in ("Estudio de demanda", "Estudio de corrientes de cortocircuito", "Coordinación de protecciones"):
        assert seccion in texto, "los tres los pide el art. 32"
    cables = {f[0]: f for t in tablas if t[0][:2] == ["Circuito", "Fases"] for f in t[1:]}
    cargas = {f[0]: f for t in tablas if t[0][:3] == ["Circuito", "Descripción", "Carga (W)"] for f in t[1:]}
    assert cables.keys() == cargas.keys() == {c.id for c in p.circuitos}
    for c in p.circuitos:
        r = p.resultados.circuitos[c.id]
        assert cables[c.id][1].split()[0] == r.calibre_fase.valor and cargas[c.id][-1].endswith(f"-{r.interruptor_a.valor} A")
        if r.caida_pct and r.caida_pct.valor is not None:
            assert cables[c.id][7] == f"{r.caida_pct.valor:.2f}".replace(".", ",")
    portada = {f[0]: f[1] for f in tablas[0]}
    assert portada["Provincia"] == "San José" and portada["Distrito"] == "REVISAR" and portada["Este, CRTM05"].startswith("490 866")
    assert "REVISAR. Falta la corriente de cortocircuito" in texto and "ninguna" in texto.lower()
    assert " None" not in texto and not any("None" in x for t in tablas for f in t for x in f)
    todo = texto + " ".join(x for t in tablas for f in t for x in f)
    assert "Acometida a TA" in todo and "tablero TA" in todo and not re.search(r"\bT\d", todo)


def test_memoria_con_cortocircuito(casa):  # noqa: F811
    _, p = casa
    campos, r = campos_de(p), p.requisitos
    servicio = r.servicio.model_copy(update={"corriente_cortocircuito_a": Dato[Positivo](valor=10_000, estado="confirmado", origen="persona")})
    _, tablas, texto = leer(Proyecto(**asentar({**campos, "requisitos": r.model_copy(update={"servicio": servicio})})))
    [t] = [t for t in tablas if t[0][0] == "Lugar"]
    assert t[1][-1] == "10 000" and "0,0240 Ω" in texto


def test_memoria_vieja_no_sale(casa):  # noqa: F811
    _, p = casa
    t = p.resultados.tableros["T1"]
    otro = t.model_copy(update={"interruptor_a": t.interruptor_a.model_copy(update={"valor": 200})})
    with pytest.raises(Desfasada):
        leer(p.model_copy(update={"resultados": p.resultados.model_copy(update={"tableros": {"T1": otro}})}))


def test_memoria_por_consola(casa, tmp_path):  # noqa: F811
    _, p = casa
    (tmp_path / "p.json").write_text(p.model_dump_json())
    (tmp_path / "u.json").write_text(LUGAR.model_dump_json())
    assert main(["memoria", str(tmp_path / "p.json"), str(tmp_path / "m.docx"), "--ubicacion", str(tmp_path / "u.json")]) == 0
    assert Document(tmp_path / "m.docx").tables


# --- Lámina ---


def test_lamina_de_ubicacion(casa, tmp_path):  # noqa: F811
    ruta, p = casa
    escribir_electrico(ruta, p, "arq", salida := tmp_path / "e.dxf", LUGAR)
    doc = ezdxf.readfile(salida)
    assert not doc.audit().errors
    hoja = [doc.layout(n) for n in doc.layouts.names() if n.startswith("E")][-1]
    assert hoja.name == "E5 UBICACIÓN" and MARCA in [t.dxf.text for t in hoja.query("TEXT")]
    [v] = [x for x in hoja.query("VIEWPORT") if x.dxf.id != 1 and "E-UBICACION" not in x.frozen_layers]
    textos = {t.dxf.text for t in doc.modelspace().query("TEXT")}
    assert {"CALLE 5", "ESCUELA", "PROYECTO"} <= textos and any("490 866" in t for t in textos)
    # El dibujo está a la escala que dice, medida desde el papel.
    assert v.dxf.view_height * 1000 / v.dxf.height * p.niveles[0].metros_por_unidad.valor * LUGAR.ancho_m / LADO == pytest.approx(escala(LUGAR), rel=0.01)
    # El lote toca la calle por arriba: el rótulo pasa a otro lado.
    [r] = [t for t in doc.modelspace().query("TEXT[layer=='E-UBICACION']") if t.dxf.text == "PROYECTO"]
    [calle] = [t for t in doc.modelspace().query("TEXT[layer=='E-UBICACION']") if t.dxf.text == "CALLE 5"]
    assert (calle.dxf.align_point - r.dxf.align_point).magnitude * p.niveles[0].metros_por_unidad.valor > 1
    escribir_electrico(ruta, p, "arq", salida, Ubicacion())
    assert "E5 UBICACIÓN" not in ezdxf.readfile(salida).layouts.names(), "vacía no sale"


# --- Servidor ---


def aprobada(web, cfg, listo):  # noqa: F811
    p, a, _ = listo
    procesar(cfg)
    d = web.get(f"/api/proyectos/{p}/diseno").json()
    web.put(f"/api/proyectos/{p}/diseno", json=envio(d))
    d = web.get(f"/api/proyectos/{p}/diseno").json()
    r = web.post(f"/api/proyectos/{p}/aprobaciones", json={"sha256": d["sha256"], "clave": CLAVE, "etapa": "diseno"})
    assert r.status_code == 201, r.text
    procesar(cfg)
    return p, a


def laminas(web, a):  # noqa: F811
    return ezdxf.read(io.StringIO(web.get(f"/api/archivos/{a}/electrico").text)).layouts.names()


def test_de_la_ubicacion_al_plano(web, cfg, listo):  # noqa: F811
    p, _, _ = listo
    ruta, datos = f"/api/proyectos/{p}/ubicacion", LUGAR.model_dump(mode="json")
    assert web.get(ruta).json()["crtm05"] is None and web.get(f"/api/proyectos/{p}/memoria").status_code == 404
    p, a = aprobada(web, cfg, listo)
    assert "E5 UBICACIÓN" not in laminas(web, a) and web.get(f"/api/proyectos/{p}").json()["ubicacion"] == {"cajetin": False, "lamina": False}

    assert web.put(ruta, json=datos).json()["crtm05"] == pytest.approx([490_866.10, 1_098_368.61], abs=0.02)
    procesar(cfg)
    assert "E5 UBICACIÓN" in laminas(web, a), "el plano sale otra vez, sin aprobar de nuevo"
    d = web.get(f"/api/proyectos/{p}").json()
    assert d["ubicacion"] == {"cajetin": False, "lamina": True} and d["diseno"]["aprobacion"]
    cuantos = len(filas(cfg, "SELECT id FROM trabajos"))
    assert web.put(ruta, json=datos).status_code == 200 and len(filas(cfg, "SELECT id FROM trabajos")) == cuantos, "sin cambios no se repite"

    r = web.get(f"/api/proyectos/{p}/memoria")
    assert r.status_code == 200 and "BORRADOR" in r.headers["content-disposition"]
    textos = [c.text for f in Document(io.BytesIO(r.content)).tables[0].rows for c in f.cells]
    assert "Cantón de prueba" in textos and any("aprobada en el programa por" in t for t in textos)
    guardado = filas(cfg, "SELECT contenido FROM revisiones") + filas(cfg, "SELECT detalle::text AS contenido FROM auditoria")
    assert not any("Cantón de prueba" in (x["contenido"] or "") for x in guardado), "la dirección no sale de su tabla"


def test_cambia_mientras_se_dibuja(web, cfg, listo, monkeypatch):  # noqa: F811
    p, a = aprobada(web, cfg, listo)
    web.put(f"/api/proyectos/{p}/ubicacion", json=LUGAR.model_dump(mode="json"))
    original, veces = trabajos._aislado, []

    def lento(*x, **k):
        if not veces:
            web.put(f"/api/proyectos/{p}/ubicacion", json=LUGAR.model_copy(update={"distrito": "Otro"}).model_dump(mode="json"))
        veces.append(1)
        return original(*x, **k)
    monkeypatch.setattr(trabajos, "_aislado", lento)
    procesar(cfg)
    assert len(veces) == 2
    assert "OTRO" in web.get(f"/api/archivos/{a}/electrico").text.upper()


@pytest.mark.parametrize("cambio, estado", [({"coordenadas": "hola"}, 400), ({"lote": [[0, 0], [10, 10], [10, 0], [0, 10]]}, 400), ({"lote": [[0, 0], [1, 1]]}, 400),
                                            ({"ancho_m": 123}, 422), ({"senas": "x" * 5000}, 422), ({"dueno": "x"}, 422)])
def test_ubicacion_que_no_se_acepta(web, listo, cambio, estado):  # noqa: F811
    p, _, _ = listo
    r = web.put(f"/api/proyectos/{p}/ubicacion", json={**LUGAR.model_dump(mode="json"), **cambio})
    assert r.status_code == estado, r.text
    assert "/" not in r.json()["detail"], "el mensaje es para una persona"


def test_quien_lee_la_ubicacion(base_datos):
    with base.conectar(base_datos) as con:
        lee = lambda rol, que: con.execute("SELECT has_table_privilege(%s, 'ubicaciones', %s) AS x", [rol, que]).fetchone()["x"]  # noqa: E731
        assert not lee("electricos_mcp", "SELECT"), "el asistente no recibe direcciones"
        assert lee("electricos_worker", "SELECT") and not lee("electricos_worker", "INSERT")


def test_ubicacion_estricta():
    with pytest.raises(ValidationError):
        Ubicacion.desde_json(json.dumps({"vias": [{"nombre": "x", "puntos": [[0, 0]]}]}))


# --- Cajetín ---

DUENO = Ubicacion(obra="Casa de prueba", propietario="Persona de Prueba", cedula="0-0000-0000", finca="0-000000-000", profesional="Ingeniera de Prueba", carne="IE-0000")


def test_cajetin(casa, tmp_path):  # noqa: F811
    ruta, p = casa
    escribir_electrico(ruta, p, "arq", salida := tmp_path / "e.dxf", DUENO)
    doc = ezdxf.readfile(salida)
    hojas = [doc.layout(n) for n in doc.layouts.names() if n.startswith("E")]
    assert len(hojas) == 4, "sin datos de lugar no hay lámina de ubicación"
    for h in hojas:
        textos = [t.dxf.text for t in h.query("TEXT")]
        assert {"CASA DE PRUEBA", "PERSONA DE PRUEBA", "0-0000-0000", "0-000000-000", "INGENIERA DE PRUEBA", "IE-0000"} <= {*textos}
        assert textos.count(REVISAR) == 2, "faltan el catastro y la dirección"
        assert all(t.dxf.color == 1 for t in h.query("TEXT") if t.dxf.text == REVISAR)
        assert all(15 < t.dxf.insert.y < 579 and t.dxf.insert.x > 15 for t in h.query("TEXT"))
    assert not any("PERSONA DE PRUEBA" in t.dxf.text for t in doc.modelspace().query("TEXT"))


def test_cajetin_con_textos_largos(casa, tmp_path):  # noqa: F811
    """El dato más largo que se acepta no tapa la firma ni el número de lámina."""
    ruta, p = casa
    u = Ubicacion(obra="W" * 200, propietario="W" * 120, profesional="W " * 60, cedula="W" * 60, carne="W" * 60, catastro="W" * 60, finca="W" * 60, senas="W" * 200, distrito="W" * 60, canton="W" * 60, provincia="W" * 60)
    escribir_electrico(ruta, p, "arq", salida := tmp_path / "e.dxf", u)
    h = ezdxf.readfile(salida).layout("E1 ILUMINACIÓN")
    y = {t.dxf.text: t.dxf.insert.y for t in h.query("TEXT")}
    assert y["FIRMA"] - 32 > y["CONTENIDO"] + 5


def test_del_cajetin_al_plano(web, cfg, listo):  # noqa: F811
    p, a = aprobada(web, cfg, listo)
    ruta = f"/api/proyectos/{p}/ubicacion"
    assert web.put(ruta, json=DUENO.model_dump(mode="json")).status_code == 200
    procesar(cfg)
    assert "PERSONA DE PRUEBA" in web.get(f"/api/archivos/{a}/electrico").text
    assert web.get(f"/api/proyectos/{p}").json()["ubicacion"] == {"cajetin": True, "lamina": False}
    textos = [c.text for f in Document(io.BytesIO(web.get(f"/api/proyectos/{p}/memoria").content)).tables[0].rows for c in f.cells]
    assert {"Persona de Prueba", "0-0000-0000", "Ingeniera de Prueba"} <= {*textos}
    guardado = filas(cfg, "SELECT contenido FROM revisiones") + filas(cfg, "SELECT detalle::text AS contenido FROM auditoria")
    assert not any("Persona de Prueba" in (x["contenido"] or "") for x in guardado), "el nombre no sale de su tabla"
    # Otro proyecto del mismo equipo empieza con el profesional, y con nada más.
    equipo = web.get(f"/api/proyectos/{p}").json()["equipo_id"]
    otro = web.post("/api/proyectos", json={"nombre": "Otra", "uso": "operacion", "equipo": equipo}).json()["id"]
    d = web.get(f"/api/proyectos/{otro}/ubicacion").json()
    assert (d["obra"], d["profesional"], d["carne"], d["propietario"], d["finca"]) == ("Otra", "Ingeniera de Prueba", "IE-0000", None, None)


def test_revision_de_antes_sin_tubo(casa):  # noqa: F811
    """Lo aprobado cuando no se calculaba el tubo de la acometida sigue dando su memoria."""
    _, p = casa
    r = p.resultados
    vieja = p.model_copy(update={"resultados": r.model_copy(update={"tableros": {k: t.model_copy(update={"tubo": None}) for k, t in r.tableros.items()}})})
    escribir(vieja, b := io.BytesIO(), "Vieja")
    tabla = next(t for t in Document(b).tables if t.rows[0].cells[0].text == "Tramo")
    assert REVISAR in [c.text for c in tabla.rows[1].cells]


def test_laminas_de_dos_archivos(casa, tmp_path):  # noqa: F811
    """Cada planta en su archivo: las láminas se numeran seguidas."""
    ruta, p = casa
    n = p.niveles[0]
    p = p.model_copy(update={"niveles": [n, n.model_copy(update={"id": "alta", "nombre": "Planta alta", "archivo_id": "arq2"})]})
    nombres = []
    for a in ("arq", "arq2"):
        escribir_electrico(ruta, p, a, salida := tmp_path / f"{a}.dxf")
        doc = ezdxf.readfile(salida)
        suyas = [x for x in doc.layouts.names() if x.startswith("E")]
        assert all(any(t.dxf.text.endswith(" DE 6") for t in doc.layout(x).query("TEXT")) for x in suyas)
        nombres += suyas
    assert [x.split()[0] for x in nombres] == [f"E{i}" for i in range(1, 7)]
