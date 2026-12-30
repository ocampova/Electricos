import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import ezdxf
import pytest
import sinteticos
from ezdxf import units

from electricos.extract.extraccion import reconocer_archivo
from electricos.ingest.convertidor import LibreDwg, OdaFileConverter
from electricos.ingest.diagnostico import diagnosticar
from electricos.ingest.lectura import sha256


@pytest.fixture
def variante(planta_dxf, tmp_path):
    """Aplica un defecto a cada planta sintética y devuelve su diagnóstico."""
    def aplicar(cambio, *args):
        ruta = tmp_path / "variante.dxf"
        cambio(ezdxf.readfile(planta_dxf[1]), *args).saveas(ruta)
        return diagnosticar(ruta)
    return aplicar


def codigos(d):
    return {h.codigo for h in d.hallazgos}


def puertas(planta_dxf):
    doc = ezdxf.readfile(planta_dxf[1])
    return len(doc.modelspace().query('INSERT[name=="PUERTA"]'))


def test_planta_limpia(planta_dxf):
    antes = sha256(planta_dxf[1]), planta_dxf[1].stat().st_mtime_ns
    d = diagnosticar(planta_dxf[1])
    assert (d.estado, d.calidad, d.hallazgos) == ("leido", "alta", [])
    assert (d.unidades.declarada, d.unidades.estimada, d.unidades.estado) == ("m", "m", "coincide")
    assert {b.nombre: b.inserciones for b in d.bloques}["PUERTA"] == puertas(planta_dxf)
    assert sum(c.entidades for c in d.capas) == d.entidades
    assert len(d.plantas) == 1
    assert d.explotados.grupos == 0
    assert (sha256(planta_dxf[1]), planta_dxf[1].stat().st_mtime_ns) == antes, "el original cambió"


def test_escala_en_mm_sin_declarar(variante):
    d = variante(sinteticos.en_milimetros, 0)
    assert (d.unidades.declarada, d.unidades.estimada, d.unidades.estado) == (None, "mm", "solo_estimada")


def test_escala_contradictoria(variante):
    d = variante(sinteticos.en_milimetros, units.M)
    assert d.unidades.estado == "contradice"
    assert d.calidad == "media" and "unidades" in codigos(d)


def test_sin_datos_de_escala(variante):
    d = variante(sinteticos.sin_puertas_ni_unidades)
    assert d.unidades.estado == "sin_datos" and d.calidad == "media"


def test_bloques_explotados(variante, planta_dxf):
    d = variante(sinteticos.explotar)
    assert d.explotados.puertas_sueltas == puertas(planta_dxf)
    assert d.explotados.grupos >= 2 and "explotados" in codigos(d)
    assert d.unidades.estimada == "m", "las puertas explotadas también sirven para la escala"


def test_una_sola_capa(variante):
    assert "una_capa" in codigos(variante(sinteticos.todo_en_capa_0))


def test_xref_sin_mostrar_la_carpeta(variante):
    d = variante(sinteticos.con_xref)
    assert [x.archivo for x in d.xrefs] == ["topografia.dwg"]
    assert d.calidad == "baja"
    assert "Nombre Privado" not in d.model_dump_json()


def test_dos_plantas(variante):
    d = variante(sinteticos.dos_plantas)
    assert len(d.plantas) == 2 and "varias_plantas" in codigos(d)


def test_modelo_vacio(tmp_path):
    ruta = tmp_path / "v.dxf"
    sinteticos.vacio().saveas(ruta)
    d = diagnosticar(ruta)
    assert (d.estado, d.calidad) == ("leido", "baja") and "modelo_vacio" in codigos(d)


@pytest.mark.parametrize("version", ["R12", "R2000", "R2010"])
def test_versiones_antiguas(tmp_path, version):
    doc = ezdxf.new(version)
    for i in range(3):
        doc.modelspace().add_arc((i * 5, 0), 0.9, 0, 90)
    doc.saveas(tmp_path / "a.dxf")
    d = diagnosticar(tmp_path / "a.dxf")
    assert d.version_dxf == version and d.unidades.estimada == "m"


@pytest.mark.parametrize("contenido", [b"", b"no es un dibujo", b"\x00\xff" * 500])
def test_ilegible(tmp_path, contenido):
    ruta = tmp_path / "x.dxf"
    ruta.write_bytes(contenido)
    d = diagnosticar(ruta)
    assert (d.estado, d.calidad) == ("ilegible", "baja")


def test_dxf_cortado_no_pasa_por_bueno(planta_dxf, tmp_path):
    datos = planta_dxf[1].read_bytes()
    ruta = tmp_path / "cortado.dxf"
    ruta.write_bytes(datos[:len(datos) * 3 // 4])
    d = diagnosticar(ruta)
    assert d.estado == "ilegible" or "reparado" in codigos(d)
    assert d.calidad != "alta"


def test_dwg_sin_convertidor(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    (tmp_path / "x.dwg").write_bytes(b"AC1032")
    d = diagnosticar(tmp_path / "x.dwg")
    assert d.estado == "necesita_dxf" and "DXFOUT" in d.hallazgos[0].accion


def test_dwg_con_convertidor_simulado(planta_dxf, tmp_path, monkeypatch):
    """Comprueba la conexión con un programa falso. No prueba la conversión real de ODA."""
    falso = tmp_path / "ODAFileConverter"
    falso.write_text(f'#!/bin/sh\ncp "{planta_dxf[1]}" "$2/$(basename "$7" .dwg).dxf"\n')
    falso.chmod(falso.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("DISPLAY", ":99")
    assert OdaFileConverter().disponible()
    (tmp_path / "x.dwg").write_bytes(b"AC1032")
    d = diagnosticar(tmp_path / "x.dwg")
    assert (d.estado, d.formato, d.calidad) == ("leido", "dwg", "alta")
    assert Path(tmp_path / "x.dwg").read_bytes() == b"AC1032"


@pytest.mark.skipif(not LibreDwg().disponible(), reason="falta Node o convertidor/node_modules")
def test_dwg_real(tmp_path):
    """El mismo dibujo en DWG y en DXF se lee igual, también con el límite de memoria del servidor."""
    from conftest import PLANTAS, generar_planta
    (tmp_path / "x.dwg").write_bytes(sinteticos.dwg())
    original = next(p for p in PLANTAS if p.stem == "casa_2_recamaras")
    a, b = reconocer_archivo(tmp_path / "x.dwg", "arq"), reconocer_archivo(generar_planta(original, tmp_path)[1], "arq")
    ver = lambda e: ([(r.tipo.valor, r.poligono) for r in e.recintos], [(x.tipo, x.extremos) for x in e.aberturas], [m.tipo for m in e.muebles])  # noqa: E731
    assert ver(a) == ver(b) and len(a.recintos) == 5
    p = subprocess.run([sys.executable, "-m", "electricos.cli", "diagnosticar", tmp_path / "x.dwg", "--json", "--limite-mb", "4096"], capture_output=True, check=True)
    assert json.loads(p.stdout)["estado"] == "leido"
    (tmp_path / "roto.dwg").write_bytes(sinteticos.dwg()[:9000])
    assert codigos(diagnosticar(tmp_path / "roto.dwg")) == {"conversion_fallida"}
