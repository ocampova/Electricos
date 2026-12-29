"""Lectura de DWG/DXF sin tocar nunca el archivo original."""
import hashlib
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import ezdxf
from ezdxf import recover
from ezdxf.audit import Auditor
from ezdxf.document import Drawing

from electricos.ingest.convertidor import Convertidor, OdaFileConverter

FORMATOS = (".dxf", ".dwg")


class ArchivoIlegible(Exception):
    pass


@dataclass
class Lectura:
    doc: Drawing
    auditor: Auditor
    reparado: bool  # la lectura normal falló y se usó la recuperación


def sha256(ruta: Path) -> str:
    with open(ruta, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _leer_dxf(ruta: Path) -> Lectura:
    try:
        doc = ezdxf.readfile(ruta)
        return Lectura(doc, doc.audit(), reparado=False)
    except Exception:  # un DXF dañado puede fallar de muchas formas: se intenta recuperar
        pass
    try:
        doc, auditor = recover.readfile(ruta)
    except Exception as e:
        raise ArchivoIlegible(f"No se pudo leer el DXF ({type(e).__name__})") from e
    if not auditor.fixes and not auditor.errors and len(doc.modelspace()) == 0:
        raise ArchivoIlegible("El archivo no contiene un dibujo DXF")
    return Lectura(doc, auditor, reparado=True)


@contextmanager
def abrir(ruta: Path, convertidor: Convertidor | None = None) -> Iterator[Lectura]:
    """Abre una copia temporal; al salir se borra. El original solo se lee."""
    ruta = Path(ruta)
    formato = ruta.suffix.lower()
    if formato not in FORMATOS:
        raise ArchivoIlegible(f"Formato no admitido: {formato or 'sin extensión'}")
    with tempfile.TemporaryDirectory(prefix="electricos_") as carpeta:
        copia = Path(carpeta) / f"entrada{formato}"
        shutil.copyfile(ruta, copia)
        if formato == ".dwg":
            dxf = Path(carpeta) / "convertido.dxf"
            (convertidor or OdaFileConverter()).convertir(copia, dxf)
            copia = dxf
        yield _leer_dxf(copia)
