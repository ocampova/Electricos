import re

import ezdxf
import pytest
import sinteticos

from electricos.ingest import dibujo as modulo
from electricos.ingest.diagnostico import analizar


def puntos(d):
    return [p for c in d.capas for t in c.trazos for p in [*t.lineas, *(b for a in t.areas for b in a)]]


def test_vista_de_la_planta(planta_dxf):
    diagnostico, d = analizar(planta_dxf[1])
    assert d.completo and max(d.ancho, d.alto) == modulo.LADO
    con_contenido = {c.nombre for c in diagnostico.capas if c.entidades and set(c.tipos) - {"INSERT"}}
    assert con_contenido <= {c.nombre for c in d.capas}
    margen = modulo.LADO * 0.02
    for p in puntos(d):
        assert -margen <= min(p) and max(p) <= modulo.LADO + margen
    assert d.por_unidad * diagnostico.ancho == pytest.approx(d.ancho, rel=1e-3)
    assert len(d.marcas["unidades"]) == len(ezdxf.readfile(planta_dxf[1]).modelspace().query('INSERT[name=="PUERTA"]'))
    assert modulo.Dibujo.desde_json(d.model_dump_json()) == d
    mini = modulo.miniatura(d)
    assert re.fullmatch("[ML0-9 ]+", mini) and len(mini) < 20_000
    assert max(map(int, re.findall(r"\d+", mini))) <= modulo.LADO_MINIATURA


def test_marca_los_bloques_explotados(planta_dxf, tmp_path):
    sinteticos.explotar(ezdxf.readfile(planta_dxf[1])).saveas(tmp_path / "x.dxf")
    diagnostico, d = analizar(tmp_path / "x.dxf")
    assert len(d.marcas["explotados"]) == diagnostico.explotados.grupos


def test_capa_apagada_se_dibuja_oculta(tmp_path):
    doc = ezdxf.new("R2018")
    doc.layers.add("Oculta", color=1).off()
    doc.modelspace().add_line((0, 0), (5, 5), dxfattribs={"layer": "Oculta"})
    doc.modelspace().add_line((0, 0), (5, 0))
    doc.saveas(tmp_path / "x.dxf")
    _, d = analizar(tmp_path / "x.dxf")
    assert {c.nombre: c.visible for c in d.capas} == {"Oculta": False, "0": True}
    assert {c.nombre: c.trazos[0].color for c in d.capas} == {"Oculta": "#ff0000", "0": "#ffffff"}


def test_plano_enorme_queda_incompleto(planta_dxf, monkeypatch):
    monkeypatch.setattr(modulo, "MAX_PUNTOS", 100)
    diagnostico, d = analizar(planta_dxf[1])
    assert not d.completo and diagnostico.calidad == "alta"


def test_si_no_se_puede_dibujar_hay_reporte(planta_dxf, monkeypatch):
    def falla(*_, **__):
        raise RuntimeError("x")
    monkeypatch.setattr(modulo.Frontend, "draw_layout", falla)
    diagnostico, d = analizar(planta_dxf[1])
    assert d is None and diagnostico.estado == "leido"


def test_json_compacto(planta_dxf):
    assert len(analizar(planta_dxf[1])[1].comprimir()) < 300_000
