import re
from pathlib import Path

import ezdxf
import pytest

from electricos_proto.dibujo.unifilar import dibujar

RAIZ = Path(__file__).parents[2]


def circuito(id_, volts=120, fases=("A",), con_neutro=True, **extra):
    return {"id": id_, "descripcion": f"Circuito {id_}", "watts": 1000, "volts": volts, "fases": list(fases),
            "con_neutro": con_neutro, **extra}


# Valores inventados: solo comprueban que el dibujo muestra lo que recibe.
PROYECTO = {
    "titulo": "PRUEBA DE DIBUJO", "servicio": "120/240 V · 1F-3H",
    "principal": {"amperios": 999, "calibre_fase": "F0", "calibre_neutro": "N0", "calibre_tierra": "T0"},
    "circuitos": [
        circuito("C1", amperios=777, calibre_fase="F1", calibre_neutro="N1", calibre_tierra="T1", tubo="D1", longitud_m=5),
        circuito("C2", 240, "AB", False, calibre_fase="F2", calibre_tierra="T2"),
        circuito("C3", 240, "AB", True, calibre_neutro="N3"),
        circuito("C4", 240, "AB", None, calibre_neutro="N4"),
        circuito("C5", fases=("B",)),
    ],
}


@pytest.fixture(scope="module")
def doc(tmp_path_factory):
    ruta = tmp_path_factory.mktemp("dxf") / "unifilar.dxf"
    dibujar(PROYECTO).saveas(ruta)
    return ezdxf.readfile(ruta)


def textos(doc):
    return [t.dxf.text for t in doc.modelspace().query("TEXT")]


def conductores(doc):
    return [t for t in textos(doc) if t.startswith("FASE ") and "TUBO" in t]


def test_dxf_valido(doc):
    assert not doc.audit().errors


def test_muestra_los_datos_recibidos_sin_limite_de_125_a(doc):
    assert "PRINCIPAL 2P-999 A" in textos(doc)
    assert textos(doc).count("1P-777 A") == 2  # diagrama y cuadro
    assert conductores(doc)[0] == "FASE F1 · NEUTRO N1 · TIERRA T1 · TUBO D1"


def test_240_con_sin_y_neutro_desconocido(doc):
    _, sin, con, desconocido, _ = conductores(doc)
    assert " · SIN NEUTRO · " in sin
    assert "NEUTRO N3" in con
    assert "NEUTRO REVISAR" in desconocido


def test_faltantes_en_capa_revisar(doc):
    marcados = [t for t in doc.modelspace().query("TEXT") if "REVISAR" in t.dxf.text]
    assert marcados and all(t.dxf.layer == "E-REVISAR" for t in marcados)
    assert "2P-REVISAR" in textos(doc)


def test_protecciones_especiales_salen_como_revisar(doc):
    assert "SUPRESOR DE SOBRETENSIONES: REVISAR" in textos(doc)
    encabezado = {t.dxf.text: t.dxf.align_point.x for t in doc.modelspace().query("TEXT")
                  if t.dxf.text in ("GFCI", "AFCI")}
    for x in encabezado.values():
        celdas = [t.dxf.text for t in doc.modelspace().query("TEXT")
                  if t.dxf.hasattr("align_point") and abs(t.dxf.align_point.x - x) < 0.01]
        assert celdas.count("REVISAR") == len(PROYECTO["circuitos"])
    assert len(encabezado) == 2


def test_nodos_por_polo(doc):
    nodos = [c for c in doc.modelspace().query("CIRCLE") if c.dxf.layer == "E-BUS"]
    assert len(nodos) == 1 + 2 + 2 + 2 + 1


@pytest.mark.parametrize("circuitos", [[], [circuito("X", fases=("C",))]])
def test_entrada_no_valida(circuitos):
    with pytest.raises(ValueError):
        dibujar({"circuitos": circuitos})


def test_sin_criterios_mexicanos_en_el_codigo():
    for ruta in (RAIZ / "prototipos/electricos_proto").rglob("*"):
        if ruta.suffix in (".py", ".json"):
            assert not re.search(r"\b127\b|\b220\b|NOM-001|\bCFE\b|\bUVIE\b", ruta.read_text(encoding="utf-8")), ruta


def test_conserva_la_licencia():
    licencia = (RAIZ / "terceros/autocad-claude-skills/LICENSE").read_text(encoding="utf-8")
    assert "Copyright (c) 2026 Santiago" in licencia
    assert licencia.strip() in (RAIZ / "prototipos/electricos_proto/dibujo/unifilar.py").read_text(encoding="utf-8")
