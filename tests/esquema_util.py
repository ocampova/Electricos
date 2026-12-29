import json
from pathlib import Path

from jsonschema import Draft202012Validator

RAIZ = Path(__file__).parents[1]


def leer(ruta):
    return json.loads((RAIZ / ruta).read_text(encoding="utf-8"))


PROYECTO = leer("esquema/proyecto.schema.json")
REGLA = leer("esquema/regla.schema.json")


def validador(definicion=None):
    """Valida un proyecto completo o una sola definición, por ejemplo "Circuito"."""
    esquema = PROYECTO if definicion is None else {"$ref": f"#/$defs/{definicion}", "$defs": PROYECTO["$defs"]}
    return Draft202012Validator(esquema)
