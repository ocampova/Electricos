"""Comprueba que los DXF sintéticos coinciden con su JSON y sirven de verdad conocida."""
import json

import ezdxf


def test_dxf_coincide_con_su_json(planta_dxf):
    origen, ruta = planta_dxf
    datos = json.loads(origen.read_text(encoding="utf-8"))
    doc = ezdxf.readfile(ruta)
    assert not doc.audit().errors
    assert doc.units == ezdxf.units.M
    msp = doc.modelspace()

    bloques = [b.dxf.name for b in msp.query("INSERT")]
    assert bloques.count("PUERTA") == sum(p.get("tipo") != "vano" for p in datos["puertas"])
    assert bloques.count("VENTANA") == len(datos["ventanas"])
    for mueble in datos["muebles"]:
        assert mueble["tipo"].upper() in bloques
    rotulos = {t.dxf.text for t in msp.query("TEXT")}
    assert {c["nombre"].upper() for c in datos["cuartos"]} <= rotulos
    assert msp.query('LWPOLYLINE[layer=="A-MUROS"]')
