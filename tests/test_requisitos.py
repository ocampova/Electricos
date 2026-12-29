"""Los datos eléctricos: qué se guarda, qué queda por revisar y qué pasa si cambian los recintos."""
import pytest
from test_recintos import aprobar, cambios, leido, planta_dxf, procesar  # noqa: F401
from test_servidor import anonimo, cfg, crear, filas, subir, web  # noqa: F401

from electricos.flujo import base, requisitos, revisiones

VACIAS = dict.fromkeys(requisitos.CondicionesEditadas.model_fields)
LLENAS = {"material_conductor": "cobre", "aislamiento": "ejemplo", "temperatura_ambiente_c": 30, "canalizacion": "PVC",
          "caida_maxima_pct": 3.5, "factor_potencia": 0.9, "material_acometida": "aluminio", "aislamiento_acometida": "XHHW-2"}


def datos(base_, **otros):
    return {"base": base_, "corriente_cortocircuito_a": None, "condiciones": VACIAS, "equipos": [], "fuera_de_alcance": [], **otros}


def equipo(**k):
    return {"id": "e1", "tipo": "cocina", "recinto_id": None, "carga_w": None, "volts": None, "con_neutro": None, **k}


@pytest.fixture
def listo(web, leido):  # noqa: F811
    """Un proyecto con los recintos aprobados."""
    p, a, r = leido
    web.put(f"/api/proyectos/{p}/recintos", json=cambios(r))
    r = web.get(f"/api/proyectos/{p}/recintos").json()
    assert aprobar(web, p, r["sha256"]).status_code == 201
    return p, a, web.get(f"/api/proyectos/{p}/recintos").json()


def test_exige_recintos_aprobados(web, leido):  # noqa: F811
    p, _, r = leido
    assert web.get(f"/api/proyectos/{p}/requisitos").json()["aprobados"] is False
    assert web.put(f"/api/proyectos/{p}/requisitos", json=datos(r["numero"])).status_code == 400
    assert web.get(f"/api/proyectos/{p}/recintos").json()["numero"] == r["numero"]


def test_vacio_queda_en_revisar(web, listo):  # noqa: F811
    p, _, r = listo
    ruta = f"/api/proyectos/{p}/requisitos"
    antes = web.get(ruta).json()
    assert not antes["completados"] and antes["aprobados"] and antes["anterior"] is None
    assert web.put(ruta, json=datos(r["numero"], equipos=[equipo()])).json() == {"numero": r["numero"] + 1}
    d = web.get(ruta).json()
    assert d["completados"]
    for dato in (*d["condiciones"].values(), d["servicio"]["corriente_cortocircuito_a"], *(d["equipos"][0][k] for k in ("carga_w", "volts", "con_neutro"))):
        assert (dato["valor"], dato["estado"]) == (None, "revisar")
    assert web.get(f"/api/proyectos/{p}").json()["requisitos"] == {"completados": True, "equipos": 1, "pendientes": 7 + 4}
    assert web.get(f"/api/proyectos/{p}").json()["recintos"]["aprobacion"], "los datos no invalidan los recintos"


def test_guardar_y_corregir(web, cfg, listo):  # noqa: F811
    p, _, r = listo
    ruta, cuarto = f"/api/proyectos/{p}/requisitos", r["recintos"][0]["id"]
    lista = [equipo(recinto_id=cuarto, carga_w=8000, volts=240, con_neutro=True), equipo(id="e2", tipo="microondas", recinto_id=cuarto, carga_w=1200, volts=120)]
    envio = datos(r["numero"], corriente_cortocircuito_a=10000, condiciones=LLENAS, equipos=lista, fuera_de_alcance=["piscina", "generador"])
    n = web.put(ruta, json=envio).json()["numero"]
    d = web.get(ruta).json()
    assert d["condiciones"]["caida_maxima_pct"] == {"valor": 3.5, "estado": "confirmado", "origen": "persona", "confianza": None}
    assert d["equipos"][1]["con_neutro"]["valor"] is True, "120 V siempre usa neutro"
    assert d["fuera_de_alcance"] == ["generador", "piscina"]
    assert web.get(f"/api/proyectos/{p}").json()["requisitos"]["pendientes"] == 0
    assert web.put(ruta, json={**envio, "base": n}).json() == {"numero": n}, "sin cambios no hay revisión nueva"
    assert web.put(ruta, json=envio).status_code == 409, "otra persona guardó antes"
    assert filas(cfg, "SELECT accion FROM auditoria ORDER BY id DESC LIMIT 1")[0]["accion"] == "requisitos_guardados"

    # Si el recinto desaparece o se lee de nuevo el plano, el equipo queda sin ubicación, no en otro cuarto.
    c = cambios({**r, "numero": n})
    c["recintos"] = c["recintos"][1:]
    assert web.put(f"/api/proyectos/{p}/recintos", json=c).status_code == 200
    d = web.get(ruta).json()
    assert [e["recinto_id"] for e in d["equipos"]] == [None, None] and d["equipos"][0]["carga_w"]["valor"] == 8000
    assert not d["aprobados"]


def test_leer_de_nuevo_suelta_los_equipos(web, cfg, listo):  # noqa: F811
    p, a, r = listo
    ruta = f"/api/proyectos/{p}/requisitos"
    web.put(ruta, json=datos(r["numero"], equipos=[equipo(recinto_id=r["recintos"][0]["id"])]))
    procesar(cfg)
    assert web.post(f"/api/archivos/{a}/reconocimiento", json={}).status_code == 202
    procesar(cfg)
    d = web.get(ruta).json()
    assert d["completados"] and d["equipos"][0]["recinto_id"] is None
    assert d["recintos"][0]["id"] == r["recintos"][0]["id"], "el id se repite: por eso hay que soltarlo"


def test_datos_que_no_se_aceptan(web, listo):  # noqa: F811
    p, _, r = listo
    n = r["numero"]
    for malo in (datos(n, equipos=[equipo(volts=208)]), datos(n, equipos=[equipo(carga_w=0)]), datos(n, equipos=[equipo(tipo="cohete")]),
                 datos(n, equipos=[equipo(recinto_id="otro")]), datos(n, equipos=[equipo(), equipo()]), datos(n, fuera_de_alcance=["x"]),
                 datos(n, condiciones={**VACIAS, "aislamiento": " "}), datos(n, condiciones={**VACIAS, "factor_potencia": 1.2}),
                 datos(n, condiciones={**VACIAS, "material_conductor": "oro"}), datos(n, corriente_cortocircuito_a=-1), datos(n, extra=1)):
        assert web.put(f"/api/proyectos/{p}/requisitos", json=malo).status_code in (400, 422), malo
    historico = crear(web, "patrones")
    assert web.get(f"/api/proyectos/{historico}/requisitos").status_code == 400


def test_sugerencias(web, cfg, listo, planta_dxf):  # noqa: F811
    p, _, r = listo
    ruta = f"/api/proyectos/{p}/requisitos"
    sugeridos = web.get(ruta).json()["sugeridos"]
    assert sugeridos and {s["tipo"] for s in sugeridos} <= {"cocina", "refrigeradora", "lavadora", "secadora"}
    s = sugeridos[0]
    web.put(ruta, json=datos(r["numero"], condiciones=LLENAS, equipos=[equipo(**s)]))
    assert s not in web.get(ruta).json()["sugeridos"], "lo que ya está en la lista no se sugiere"

    # La casa siguiente puede partir de las mismas condiciones, solo como propuesta.
    otra = crear(web)
    subir(web, otra, planta_dxf[1].read_bytes())
    procesar(cfg)
    d = web.get(f"/api/proyectos/{otra}/requisitos").json()
    assert d["anterior"]["condiciones"] == LLENAS and d["condiciones"]["aislamiento"]["valor"] is None
    ajeno = filas(cfg, "INSERT INTO equipos (nombre) VALUES ('Otro') RETURNING id")[0]["id"]
    with base.conectar(cfg.base_datos) as con:
        con.execute("UPDATE proyectos SET equipo_id = %s WHERE id = %s", [ajeno, otra])
        assert requisitos.del_equipo(con, otra) is None, "nunca de otro equipo"
        assert revisiones.ultima(con, otra)["numero"] == 1


def test_calculo(web, leido, listo):  # noqa: F811
    p, _, r = listo
    ruta = f"/api/proyectos/{p}/calculo"
    d = web.get(ruta).json()
    assert d["aprobados"] and len(d["supuestos"]) == 6 and d["norma"] == "NFPA 70, 2020"
    assert d["tableros"][0]["resultados"]["interruptor_a"]["valor"] >= 100
    assert {v["estado"] for c in d["circuitos"] for v in c["resultados"].values() if v} == {"revisar"}
    usadas = {x for c in d["circuitos"] for v in c["resultados"].values() if v for x in v["reglas"]}
    assert usadas <= {x["id"] for x in d["reglas"]}
    web.put(f"/api/proyectos/{p}/requisitos", json=datos(r["numero"], condiciones={**LLENAS, "aislamiento": "THHN"}, corriente_cortocircuito_a=10000))
    d = web.get(ruta).json()
    assert d["supuestos"] == {} and d["tableros"][0]["resultados"]["capacidad_interruptiva_a"]["valor"] == 10000
    # Sin la aprobación de los recintos no hay cálculo.
    c = cambios({**r, "numero": d["numero"]})
    c["recintos"] = c["recintos"][1:]
    web.put(f"/api/proyectos/{p}/recintos", json=c)
    assert web.get(ruta).json() == {"numero": d["numero"] + 1, "aprobados": False}
