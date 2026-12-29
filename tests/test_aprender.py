"""El programa aprende de lo que se repite, lo mide y una persona decide."""
import json

import psycopg
import pytest
from test_diseno import campos_de_plano, casa, envio  # noqa: F401
from test_recintos import aprobar, cambios, planta_dxf, procesar  # noqa: F401
from test_servidor import CLAVE, anonimo, cfg, crear, filas, subir, web  # noqa: F401

from electricos.diseno.criterios import LIBRES, Casa, Criterios, diferencia, sugerir
from electricos.diseno.propuesta import proponer
from electricos.flujo import base
from electricos.modelo import Proyecto


@pytest.fixture(scope="module")
def propuesta(casa):  # noqa: F811
    campos = proponer(campos_de_plano(casa[0]))
    return Proyecto(**campos)


def corregir(p, f):
    """La misma casa con cada dispositivo pasado por `f`: None lo quita."""
    return p.model_copy(update={"dispositivos": [x for d in p.dispositivos if (x := f(d))]})


def a_altura(tipo, m):
    return lambda d: d.model_copy(update={"altura_m": d.altura_m.model_copy(update={"valor": m})}) if d.tipo == tipo else d


def casas(p, *finales):
    return [Casa(str(i), p, x) for i, x in enumerate(finales)]


def test_una_altura_repetida_se_aprende_y_se_mide(propuesta):
    bajo = corregir(propuesta, a_altura("apagador", 1.05))
    assert sugerir(casas(propuesta, bajo, bajo), Criterios()) == [], "dos casas no bastan"
    assert sugerir(casas(propuesta, bajo, bajo, propuesta, propuesta, propuesta), Criterios()) == [], "ni una minoría"
    [s] = sugerir(casas(propuesta, bajo, bajo, bajo), Criterios())
    assert (s.clave, s.dato, s.veces, s.de) == ("altura:apagador", {"tipo": "apagador", "valor": 1.05}, 3, 3)
    assert s.antes > 0 and s.despues == 0
    otra = Proyecto(**proponer({k: getattr(propuesta, k) for k in Proyecto.model_fields}, s.criterios))
    assert {d.altura_m.valor for d in otra.dispositivos if d.tipo == "apagador"} == {1.05}
    assert sugerir(casas(propuesta, bajo, bajo, bajo), s.criterios) == [], "lo adoptado no se vuelve a sugerir"
    assert sugerir(casas(propuesta, bajo, bajo, bajo), Criterios(), {s.clave: 3}) == [], "lo descartado tampoco"
    assert sugerir(casas(propuesta, bajo, bajo, bajo, bajo), Criterios(), {s.clave: 3}), "hasta que más casas lo respalden"


def test_si_cada_casa_dice_otra_cosa_no_hay_costumbre(propuesta):
    finales = [corregir(propuesta, a_altura("apagador", h)) for h in (0.6, 1.0, 1.4, 1.8)]
    assert sugerir(casas(propuesta, *finales), Criterios()) == []


def test_quitar_y_agregar(propuesta):
    tipo_de = {r.id: r.tipo.valor for r in propuesta.recintos}
    tv = next(d for d in propuesta.dispositivos if d.tipo == "toma-tv" and tipo_de[d.recinto_id] == "dormitorio")
    sin = corregir(propuesta, lambda d: None if d.tipo == "toma-tv" and tipo_de.get(d.recinto_id) == "dormitorio" else d)
    [s] = sugerir(casas(propuesta, sin, sin, sin), Criterios())
    assert s.dato == {"cuarto": "dormitorio", "tipo": "toma-tv"} and s.despues < s.antes
    otra = Proyecto(**proponer({k: getattr(propuesta, k) for k in Proyecto.model_fields}, s.criterios))
    assert not [d for d in otra.dispositivos if d.tipo == "toma-tv" and tipo_de[d.recinto_id] == "dormitorio"]
    assert tv.tipo in LIBRES

    # Quitar los tomacorrientes que pide la norma no se aprende, aunque se repita.
    sin = corregir(propuesta, lambda d: None if d.tipo == "toma" and tipo_de.get(d.recinto_id) == "dormitorio" else d)
    assert not [s for s in sugerir(casas(propuesta, sin, sin, sin, sin), Criterios()) if s.clave.startswith("quitar")]

    persona = tv.procedencia.model_copy(update={"origen": "ingeniero", "metodo": "marcado en la web"})
    dormitorios = [r for r in propuesta.recintos if r.tipo.valor == "dormitorio"]
    nuevas = [tv.model_copy(update={"id": f"m{i}", "tipo": "telecom", "recinto_id": r.id, "nivel_id": r.nivel_id, "posicion": r.poligono[0], "procedencia": persona})
              for i, r in enumerate(dormitorios)]
    con = propuesta.model_copy(update={"dispositivos": [*propuesta.dispositivos, *nuevas]})
    sugeridas = {s.clave: s for s in sugerir(casas(propuesta, con, con, con), Criterios())}
    assert sugeridas["agregar:dormitorio:telecom"].dato["valor"] == 1


def test_diferencia(propuesta):
    assert diferencia(propuesta, propuesta) == 0
    assert diferencia(propuesta, propuesta.model_copy(update={"dispositivos": propuesta.dispositivos[1:]})) == 1
    d = propuesta.dispositivos[0]
    lejos = d.model_copy(update={"posicion": (d.posicion[0] + 1.5, d.posicion[1])})
    assert diferencia(propuesta, propuesta.model_copy(update={"dispositivos": [lejos, *propuesta.dispositivos[1:]]})) in (0.5, 1.5)


# --- Servidor ---

def aprobar_casa(web, cfg, dxf, altura=None, especial=False, entregar=True):  # noqa: F811
    """Una casa de principio a fin, con la altura de los apagadores corregida."""
    p = crear(web)
    subir(web, p, dxf)
    procesar(cfg)
    ruta = f"/api/proyectos/{p}"
    web.put(f"{ruta}/recintos", json=cambios(web.get(f"{ruta}/recintos").json()))
    assert aprobar(web, p, web.get(f"{ruta}/recintos").json()["sha256"]).status_code == 201
    if altura:
        e = envio(web.get(f"{ruta}/diseno").json())
        for d in e["dispositivos"]:
            if d["tipo"].startswith("apagador"):
                d["altura_m"] = altura
        assert web.put(f"{ruta}/diseno", json=e).status_code == 200
    d = web.get(f"{ruta}/diseno").json()
    assert web.post(f"{ruta}/aprobaciones", json={"sha256": d["sha256"], "clave": CLAVE, "etapa": "diseno", "especial": especial}).status_code == 201
    if entregar:
        assert web.post(f"{ruta}/entrega", json={}).status_code == 201
    return p


def test_de_las_correcciones_a_la_casa_siguiente(web, cfg, planta_dxf):  # noqa: F811
    equipo = web.get("/api/yo").json()["equipos"][0]["id"]
    ruta = f"/api/equipos/{equipo}/aprendizaje"
    dxf = planta_dxf[1].read_bytes()
    vacio = web.get(ruta).json()
    assert (vacio["casas"], vacio["sugerencias"], vacio["costumbres"], vacio["numero"]) == (0, [], [], 0)

    aprobar_casa(web, cfg, dxf, 1.05)
    aprobar_casa(web, cfg, dxf, 1.05)
    aprobar_casa(web, cfg, dxf, 1.05, especial=True)
    aprobar_casa(web, cfg, dxf, 1.05, entregar=False)
    v = web.get(ruta).json()
    assert v["casas"] == 2 and v["sugerencias"] == [], "la casa especial no enseña, y la que no se ha entregado tampoco"
    reservado = crear(web, "reservado")
    tercera = aprobar_casa(web, cfg, dxf, 1.05)
    v = web.get(ruta).json()
    s = next(s for s in v["sugerencias"] if s["tipo"] == "apagador")
    assert v["casas"] == 3 and (s["que"], s["valor"], s["veces"], s["de"]) == ("altura", 1.05, 3, 3) and len(v["acierto"]) == 3
    # Aunque un reservado tuviera una aprobación, no participa.
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE proyectos SET uso = 'reservado' WHERE id = %s", [tercera])
    assert web.get(ruta).json()["casas"] == 2 and reservado
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE proyectos SET uso = 'operacion' WHERE id = %s", [tercera])

    assert web.post(ruta, json={"accion": "adoptar", "huella": "otra"}).status_code == 409
    assert web.post(ruta, json={"accion": "adoptar", "huella": s["huella"]}).status_code == 201
    assert web.post(ruta, json={"accion": "adoptar", "huella": s["huella"]}).status_code == 409, "dos veces no"
    v = web.get(ruta).json()
    assert v["numero"] == 1 and {"que": "altura", "tipo": "apagador", "valor": 1.05} in v["costumbres"]
    assert not [x for x in v["sugerencias"] if x["tipo"] == "apagador"] and v["versiones"][0]["nombre"] == "Ana Prueba"

    # La casa siguiente ya sale así, y no hay nada que corregir.
    cuarta = aprobar_casa(web, cfg, dxf)
    d = web.get(f"/api/proyectos/{cuarta}/diseno").json()
    assert {x["altura_m"]["valor"] for x in d["dispositivos"] if x["tipo"] == "apagador"} == {1.05} and d["tipos"]["apagador"]["altura_m"] == 1.05
    assert d["aprobacion"]["acierto"]["sin_cambio"] == d["aprobacion"]["acierto"]["propuestos"]

    # Volver atrás es otra versión; el historial no se borra.
    assert web.post(f"{ruta}/volver", json={"numero": 5}).status_code == 400
    assert web.post(f"{ruta}/volver", json={"numero": 0}).status_code == 201
    v = web.get(ruta).json()
    assert v["numero"] == 2 and v["costumbres"] == []
    with pytest.raises(psycopg.Error), base.conectar(cfg.base_datos) as con:
        con.execute("DELETE FROM criterios")
    acciones = [f["accion"] for f in filas(cfg, "SELECT accion FROM auditoria WHERE accion LIKE 'criterios%%' ORDER BY id")]
    assert acciones == ["criterios_cambiados"] * 2


def test_descartar_y_permisos(web, cfg, planta_dxf):  # noqa: F811
    equipo = web.get("/api/yo").json()["equipos"][0]["id"]
    ruta = f"/api/equipos/{equipo}/aprendizaje"
    for _ in range(3):
        aprobar_casa(web, cfg, planta_dxf[1].read_bytes(), 1.05)
    s = next(s for s in web.get(ruta).json()["sugerencias"] if s["tipo"] == "apagador")
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE miembros SET rol = 'miembro'")
    assert web.get(ruta).status_code == 200
    assert web.post(ruta, json={"accion": "adoptar", "huella": s["huella"]}).status_code == 403
    assert web.post(f"{ruta}/volver", json={"numero": 0}).status_code == 403
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE miembros SET rol = 'admin'")
    assert web.post(ruta, json={"accion": "descartar", "huella": s["huella"]}).status_code == 201
    assert not [x for x in web.get(ruta).json()["sugerencias"] if x["tipo"] == "apagador"]


def test_los_criterios_no_tocan_reglas_ni_calculos():
    assert set(Criterios.model_fields) == {"alturas", "luces_cada_m", "quitar", "agregar", "tablero", "un_tablero"}
    assert json.loads(Criterios().model_dump_json())
