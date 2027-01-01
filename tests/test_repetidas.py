"""La misma casa dibujada varias veces en un archivo."""
import ezdxf
import pytest
import sinteticos
from shapely import box

from electricos.extract.extraccion import reconocer
from electricos.extract.repetidas import IGUAL, PARECIDA, Casa, escoger, semejanza


def casa(x=0.0, y=0.0, nivel="n1", ancho=3.0, completa=10, **mas):
    """Tres cuartos en fila y uno atrás."""
    cuartos = [box(x, y, x + ancho, y + 4), box(x + ancho + 0.1, y, x + 6, y + 4), box(x + 6.1, y, x + 9, y + 4), box(x, y + 4.1, x + 5, y + 7)]
    return Casa(nivel, cuartos, {f"{nivel}-{x}-{i}" for i in range(4)}, completa, **{"gradas": False, **mas})


def test_queda_la_mas_completa():
    a, b, c = casa(completa=4), casa(20, completa=12), casa(0, 20, completa=9)
    copias, dudosas = escoger([a, b, c])
    assert [(x is a or x is c) and q is b for x, q in copias] == [True, True] and not dudosas


def test_vecinas_en_el_terreno_no_son_copias():
    """Dos casas iguales a dos metros son dos casas; a veinte, es otra vez el dibujo."""
    assert escoger([casa(), casa(11)])[0] == []
    assert len(escoger([casa(), casa(20)])[0]) == 1


def test_otra_version_solo_se_avisa():
    a, b = casa(), casa(20, ancho=3.8, completa=5)
    assert PARECIDA <= semejanza(a, b) < IGUAL
    copias, dudosas = escoger([a, b])
    assert copias == [] and len(dudosas) == 1 and dudosas[0][0] is b


def test_plantas_con_titulo():
    """Un segundo piso igual al primero no es una copia, pero dos dibujos del primero sí."""
    baja, alta, otra = casa(titulo="Planta baja"), casa(20, titulo="Planta alta"), casa(40, titulo="Planta baja", completa=3)
    copias, dudosas = escoger([baja, alta, otra])
    assert len(copias) == 1 and copias[0][0] is otra and copias[0][1] is baja and not dudosas
    assert escoger([casa(titulo="Planta alta"), casa(20)]) == ([], [])


def test_con_gradas_y_sin_titulo_se_pregunta():
    assert [len(x) for x in escoger([casa(gradas=True), casa(20, gradas=True)])] == [0, 1]


def test_los_pisos_salen_del_mismo_dibujo():
    def alta(x, nivel, completa):
        return Casa(nivel, [box(x, 0, x + 4, 3), box(x + 4.1, 0, x + 8, 3), box(x, 3.1, x + 8, 9)], {f"{nivel}{x}"}, completa, False)
    uno, dos = [casa(nivel="n1", completa=11), alta(20, "n1", 5)], [casa(nivel="n2", completa=10), alta(20, "n2", 9)]
    copias, _ = escoger([*uno, *dos])
    assert {c.nivel for c, _ in copias} == {"n1"} and {q.nivel for _, q in copias} == {"n2"}


@pytest.mark.parametrize("con_nombres", [True, False])
def test_en_un_plano(planta_dxf, con_nombres):
    """La copia modulada suele venir sin los nombres de los cuartos."""
    sola = reconocer(ezdxf.readfile(planta_dxf[1]), "arq")
    doc = sinteticos.dos_plantas(ezdxf.readfile(planta_dxf[1]))
    if not con_nombres:
        for t in [t for t in doc.modelspace().query("TEXT MTEXT") if t.dxf.insert.x < 50]:
            doc.modelspace().delete_entity(t)
    e = reconocer(doc, "arq")
    assert len(e.niveles) == 1 and sorted(r.tipo.valor for r in e.recintos) == sorted(r.tipo.valor for r in sola.recintos)
    assert (len(e.aberturas), len(e.muebles)) == (len(sola.aberturas), len(sola.muebles))
    assert [a.nivel_id for a in e.avisos if a.codigo == "casa_repetida"] == [e.niveles[0].id]
    if not con_nombres:
        assert e.niveles[0].region[0][0] > 50, "queda la que tiene los nombres"
