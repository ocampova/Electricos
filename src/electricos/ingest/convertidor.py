"""Conversión DWG <-> DXF detrás de una interfaz reemplazable."""
import shutil
from pathlib import Path
from typing import Protocol

from ezdxf.addons import odafc


class ConversionNoDisponible(Exception):
    """No hay un convertidor instalado: el sistema sigue funcionando con DXF."""


class ConversionFallida(Exception):
    pass


class Convertidor(Protocol):
    nombre: str

    def disponible(self) -> bool: ...

    def convertir(self, origen: Path, destino: Path) -> None:
        """La extensión de `destino` define el formato. No sobrescribe archivos."""


class OdaFileConverter:
    nombre = "ODA File Converter"

    def disponible(self) -> bool:
        return shutil.which("ODAFileConverter") is not None

    def convertir(self, origen: Path, destino: Path) -> None:
        if not self.disponible():
            raise ConversionNoDisponible("ODA File Converter no está instalado")
        try:
            odafc.convert(origen, destino, version="R2018", audit=False)
        except (odafc.ODAFCError, OSError, KeyError) as e:  # KeyError: sin Xvfb ni DISPLAY
            raise ConversionFallida(f"{type(e).__name__}: {e}") from e
        if not destino.is_file():
            raise ConversionFallida("el convertidor no generó el archivo")
