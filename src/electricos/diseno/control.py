"""Qué enciende cada apagador: la letra que lo une con sus luces y los conductores que eso agrega a la tubería.

Es como se rotula en los planos de la oficina: la S lleva las letras de sus luces, con un 3 delante si es de tres vías."""
import math
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import count, pairwise

from electricos.diseno.asentar import TABLERO
from electricos.diseno.catalogo import clase
from electricos.diseno.edificio import de_dispositivo, es_edificio
from electricos.modelo import Dispositivo, Proyecto

ABECEDARIO = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "LL", "M", "N", "Ñ", "O", "P", "Q", "R", "S", "T", "U", "V", "W", "X", "Y", "Z"]


def letra(i: int) -> str:
    """A, B… Z y después A1, B1…"""
    vuelta, k = divmod(i, len(ABECEDARIO))
    return f"{ABECEDARIO[k]}{vuelta or ''}"


@dataclass
class Control:
    letras: dict[str, str] = field(default_factory=dict)  # de cada luz
    apagadores: dict[str, str] = field(default_factory=dict)  # lo que dice al lado de la S
    bajadas: dict[str, tuple[str, int]] = field(default_factory=dict)  # apagador: la luz de la que baja su tubo y cuántos conductores lleva
    retornos: dict[tuple[str, str], int] = field(default_factory=dict)  # (desde, hasta) de la ruta: conductores además de fase, neutro y tierra


def _camino(padre: dict[str, str], a: str, b: str) -> set[tuple[str, str]]:
    """Los tramos (desde, hasta) entre dos salidas del mismo circuito."""
    def subir(x: str) -> list[str]:
        lista = [x]
        while lista[-1] in padre:
            lista.append(padre[lista[-1]])
        return lista
    x, y = subir(a), subir(b)
    if x[-1] != y[-1]:
        return set()
    comunes = {*x} & {*y}
    return {(padre[i], i) for i in (*x, *y) if i not in comunes}


def grupo_de(d: Dispositivo) -> tuple:
    """Las luces que enciende una misma tecla: las de un cuarto, y aparte la del lavatorio, la colgante, el extractor y el proyector."""
    return d.nivel_id, d.recinto_id, d.tipo if d.tipo in ("luz-pared", "colgante", "extractor", "proyector") else "cielo"


def control(p: Proyecto, tramos: dict[str, list[tuple[str, str, float]]]) -> Control:
    por_id = {d.id: d for d in p.dispositivos}
    unidad = de_dispositivo(p) if es_edificio(p) else {}
    enciende: dict[str, list[str]] = defaultdict(list)  # de cada luz, sus apagadores
    for d in p.dispositivos:
        if clase(d.tipo) == "apagador":
            for i in dict.fromkeys(d.controla):
                if i in por_id:
                    enciende[i].append(d.id)
    # En el orden del recorrido, para que las letras sigan la tubería.
    orden = dict.fromkeys([b for lista in tramos.values() for _, b, _ in lista] + [d.id for d in p.dispositivos])
    grupos: dict[tuple[tuple[str, ...], tuple], list[str]] = {}
    for i in orden:
        if i in enciende:
            grupos.setdefault((tuple(sorted(enciende[i])), grupo_de(por_id[i])), []).append(i)
    r, van = Control(), defaultdict(count)
    padre = {b: a for lista in tramos.values() for a, b, _ in lista if a != TABLERO}
    rotulos, lleva, sale, fase = defaultdict(list), defaultdict(int), {}, set()

    def lejos(a: Dispositivo, b: Dispositivo) -> tuple[bool, float]:
        return a.nivel_id != b.nivel_id, math.dist(a.posicion, b.posicion)
    for (apagadores, _), luces in grupos.items():
        nombre = letra(next(van[unidad.get(luces[0])]))
        r.letras.update(dict.fromkeys(luces, nombre))
        for i in apagadores:
            rotulos[i].append(nombre)
            suyas = [por_id[x] for x in por_id[i].controla if x in por_id]
            sale.setdefault(i, min(suyas, key=lambda x: lejos(por_id[i], x)).id)
        # Con un apagador bajan la fase y el retorno. Con varios, dos viajeros van de uno al siguiente.
        n = len(apagadores)
        fase.add(apagadores[0])
        for k, i in enumerate(apagadores):
            lleva[i] += 1 if n == 1 else 2 if k == 0 else 3 if k == n - 1 else 4
        pasa: dict[tuple[str, str], int] = defaultdict(int)
        for a, b in pairwise(apagadores):
            for t in _camino(padre, sale[a], sale[b]):
                pasa[t] += 2
        for t in set().union(*(_camino(padre, sale[apagadores[-1]], x) for x in luces)):
            pasa[t] += 1
        for t, cuantos in pasa.items():
            r.retornos[t] = r.retornos.get(t, 0) + cuantos
    for i, suyas in rotulos.items():
        r.apagadores[i] = ("3" if por_id[i].tipo == "apagador-3v" else "") + ",".join(suyas)
        r.bajadas[i] = sale[i], lleva[i] + (i in fase) + 2  # y el neutro de previsión y la tierra
    return r
