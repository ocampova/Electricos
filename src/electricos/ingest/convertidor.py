"""Conversión DWG <-> DXF detrás de una interfaz reemplazable."""
import os
import shutil
import subprocess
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


class LibreDwg:
    """LibreDWG en WebAssembly, en un proceso aparte. Solo pasa de DWG a DXF."""

    nombre = "LibreDWG"
    LIMITE_S = 120

    @property
    def programa(self) -> Path:
        return Path(os.environ.get("ELECTRICOS_CONVERTIDOR") or Path(__file__).parents[3] / "convertidor") / "dwg2dxf.mjs"

    def disponible(self) -> bool:
        return shutil.which("node") is not None and (self.programa.parent / "node_modules").is_dir()

    def convertir(self, origen: Path, destino: Path) -> None:
        if not self.disponible():
            raise ConversionNoDisponible("LibreDWG no está instalado")
        try:
            # Sin esa opción Node aparta 8 GB de direcciones y no arranca con el límite de memoria del análisis.
            p = subprocess.run(["node", "--disable-wasm-trap-handler", self.programa, origen, destino], capture_output=True, timeout=self.LIMITE_S, check=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ConversionFallida(type(e).__name__) from e
        if p.returncode or not destino.is_file():
            raise ConversionFallida(p.stderr.decode(errors="replace")[-300:] or "el convertidor no generó el archivo")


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


def instalado() -> Convertidor:
    """El que haya; ODA primero si alguien lo instaló."""
    return oda if (oda := OdaFileConverter()).disponible() else LibreDwg()
