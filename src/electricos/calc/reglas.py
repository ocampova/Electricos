"""Lee las reglas y decide el estado de cada resultado. Una regla en borrador solo puede dar "revisar"."""
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

import yaml

from electricos.modelo import Dato, Norma, Regla, Resultado, Validacion

NORMA = Norma(id="codigo-electrico-cr", edicion="NFPA 70, 2020")  # vigente desde el 10 de julio de 2024: docs/norma.md
COMUN = {"version": 1, "norma": "NFPA 70, Código Eléctrico de Costa Rica", "edicion": "2020", "estado": "borrador",
         "aprobada_por": None, "fecha_aprobacion": None, "pruebas": []}


@dataclass(frozen=True)
class Reglas:
    por_id: dict[str, Regla]

    def valor(self, id_: str, clave: str):
        return self.por_id[id_].parametros[clave]

    def resultado(self, valor, reglas: Iterable[str], entradas: Iterable[Dato | Resultado] = (), falta: str | None = None) -> Resultado:
        """`entradas` son los datos y resultados de los que depende: si uno no está firme, este tampoco."""
        reglas, entradas = list(dict.fromkeys(reglas)), list(entradas)
        if valor is None:
            return Resultado(valor=None, estado="revisar", reglas=reglas, motivo=falta or "Falta un dato")
        motivos = []
        if any(self.por_id[r].estado != "aprobada" for r in reglas):
            motivos.append("Reglas sin aprobar")
        if any(e.estado != "confirmado" for e in entradas if isinstance(e, Dato)):
            motivos.append("Datos sin confirmar")
        if not motivos and any(e.estado != "aprobado" for e in entradas if isinstance(e, Resultado)):
            motivos.append("Depende de un resultado por revisar")
        if not reglas:
            motivos.append("Sin regla que lo respalde")
        return Resultado(valor=valor, estado="revisar" if motivos else "aprobado", reglas=reglas,
                         motivo=". ".join(motivos) or None)

    def validar(self, id_: str, objeto: str, cumple: bool | None, motivo: str, entradas: Iterable[Dato | Resultado] = ()) -> Validacion:
        regla = self.por_id[id_]
        firme = regla.estado == "aprobada" and all(e.estado in ("confirmado", "aprobado") for e in entradas)
        return Validacion(regla_id=id_, regla_version=regla.version, objeto_id=objeto, motivo=motivo,
                          resultado="revisar" if cumple is None or not firme else "cumple" if cumple else "no_cumple")


def leer(texto: str) -> Reglas:
    reglas = [Regla(**{**COMUN, **r}) for r in yaml.safe_load(texto)]
    if len({r.id for r in reglas}) != len(reglas):
        raise ValueError("ids de reglas repetidos")
    return Reglas({r.id: r for r in reglas})


@cache
def cargar() -> Reglas:
    return leer((files("electricos.calc") / "reglas.yaml").read_text(encoding="utf-8"))
