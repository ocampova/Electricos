"""Tipos de dispositivo, símbolos y capas. El editor web y el DXF usan los mismos."""
from functools import cache
from importlib.resources import files
from typing import Literal

import yaml
from pydantic import Field

from electricos.modelo import Modelo


class Simbolo(Modelo):
    lineas: list[list[float]] = []
    circulos: list[tuple[float, float, float]] = []
    rellenos: list[list[float]] = []
    texto: str | None = None
    texto_en: tuple[float, float] = (0, 0)
    texto_alto: float = 0.13


class Tipo(Modelo):
    nombre: str
    clase: Literal["toma", "luz", "apagador", "equipo", "detector", "telecom", "servicio", "tablero"]
    volts: Literal[120, 240] | None
    muro: bool
    capa: str
    altura_m: float | None
    simbolo: Simbolo


class Capa(Modelo):
    nombre: str
    color: int = Field(ge=1, le=255)


class Catalogo(Modelo):
    capas: dict[str, Capa]
    tipos: dict[str, Tipo]


@cache
def catalogo() -> Catalogo:
    datos = yaml.safe_load((files("electricos.diseno") / "catalogo.yaml").read_text(encoding="utf-8"))
    c = Catalogo.model_validate(datos, strict=False)
    if sobra := {t.capa for t in c.tipos.values()} - c.capas.keys():
        raise ValueError(f"capas sin definir: {sobra}")
    return c


def clase(tipo: str) -> str | None:
    t = catalogo().tipos.get(tipo)
    return t and t.clase


CON_CIRCUITO = ("toma", "luz", "equipo", "detector")
