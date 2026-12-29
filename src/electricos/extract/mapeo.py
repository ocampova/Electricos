"""Reglas configurables para reconocer capas, bloques y nombres de recintos."""
import os
import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from pathlib import Path

import yaml

Reglas = dict[str, list[re.Pattern]]


def normalizar(texto: str) -> str:
    """Sin tildes, en minúsculas y con los separadores de las capas como espacios."""
    plano = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[\s_$|]+", " ", plano).strip()


@dataclass(frozen=True)
class Mapeo:
    capas: Reglas
    bloques: Reglas
    recintos: Reglas
    exteriores: frozenset[str]
    simbolos: Reglas
    capas_electricas: list[re.Pattern]
    plantas: Reglas

    @staticmethod
    def _primera(reglas: Reglas, texto: str) -> str | None:
        texto = normalizar(texto)
        return next((clave for clave, patrones in reglas.items() if any(p.search(texto) for p in patrones)), None)

    def capa(self, nombre: str) -> str | None:
        """'ignorar', 'muros', 'ventanas' o None si el nombre no dice nada."""
        return self._primera({"ignorar": self.capas["ignorar"], **self.capas}, nombre)

    def bloque(self, nombre: str) -> str | None:
        return self._primera(self.bloques, nombre)

    def simbolo(self, texto: str) -> str | None:
        """El tipo de dispositivo según el nombre de un bloque o su descripción en la simbología."""
        return self._primera(self.simbolos, texto)

    def capa_electrica(self, nombre: str) -> bool:
        return self.capa(nombre) not in ("muros", "ventanas") and any(p.search(normalizar(nombre)) for p in self.capas_electricas)

    def recinto(self, texto: str) -> str | None:
        """Solo textos cortos: una nota que menciona la cocina no es el nombre de un recinto."""
        return self._primera(self.recintos, texto) if len(texto) <= 40 else None

    def planta(self, texto: str) -> str | None:
        """Nombre de la planta que titula un texto. «Sube a segundo nivel», junto a las gradas, no es un título."""
        if len(texto) > 80 or re.search(r"\b(sube|baja|bajar|subir|va|hacia|ver|viene) (a|al|de|del|la|en)\b", normalizar(texto)):
            return None
        return self._primera(self.plantas, texto)

    def altura(self, nombre: str) -> int | None:
        """El lugar de una planta contando desde abajo, o None si su nombre no lo dice."""
        n = self.planta(nombre)
        return None if n is None else list(self.plantas).index(n)

    def de_abajo_arriba[T](self, niveles: list[T]) -> list[T]:
        """Ordena las plantas si se sabe la altura de todas; si no, las deja como están."""
        alturas = [self.altura(n.nombre) for n in niveles]
        return niveles if None in alturas else [n for _, n in sorted(zip(alturas, niveles, strict=True), key=lambda x: x[0])]


def leer(texto: str) -> Mapeo:
    datos = yaml.safe_load(texto)

    def reglas(seccion: str) -> Reglas:
        return {k: [re.compile(p) for p in v] for k, v in datos.get(seccion, {}).items()}
    return Mapeo(reglas("capas"), reglas("bloques"), reglas("recintos"), frozenset(datos["exteriores"]),
                  reglas("simbolos"), [re.compile(p) for p in datos.get("capas_electricas", [])], reglas("plantas"))


@cache
def cargar() -> Mapeo:
    propio = os.environ.get("ELECTRICOS_MAPEO")
    ruta = Path(propio) if propio else files("electricos.extract") / "base.yaml"
    return leer(ruta.read_text(encoding="utf-8"))
