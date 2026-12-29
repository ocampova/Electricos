import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).parents[1]
PLANTAS = sorted((RAIZ / "tests/plantas").glob("*.json"))


@pytest.fixture(scope="session", params=PLANTAS, ids=lambda p: p.stem)
def planta_dxf(request, tmp_path_factory):
    """(JSON de origen, DXF sintético): el JSON sirve como verdad conocida para probar un lector de DXF."""
    salida = tmp_path_factory.mktemp("plantas") / f"{request.param.stem}.dxf"
    subprocess.run([sys.executable, RAIZ / "terceros/autocad-claude-skills/planta_arquitectonica.py",
                    request.param, salida], check=True, capture_output=True, text=True)
    return request.param, salida
