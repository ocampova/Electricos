import random
import resource
import time

from electricos.ingest.geometria import agrupar


def test_agrupa_por_cercania():
    cajas = [(0, 0, 1, 1), (1.5, 0, 2, 1), (10, 0, 11, 1), (5, 5, 5, 5)]
    assert sorted(map(sorted, agrupar(cajas, 1))) == [[0, 1], [2], [3]]
    assert agrupar([], 1) == []


def test_dibujo_denso_no_agota_la_memoria():
    """100 mil líneas encimadas: comparando pares serían cientos de millones."""
    azar = random.Random(1)
    puntos = [(azar.random() * 20, azar.random() * 20) for _ in range(100_000)]
    antes, inicio = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, time.monotonic()
    [grupo] = agrupar([(x, y, x + 1, y + 1) for x, y in puntos], 2)
    assert len(grupo) == 100_000
    assert time.monotonic() - inicio < 30
    assert (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - antes) / 1024 < 1000
