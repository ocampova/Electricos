"""Reglas que necesitan la aprobación de un ingeniero antes de dar un resultado.

Mientras falte la aprobación, sus datos o el evaluador, el resultado es "revisar":
nunca "sí" ni "no".
"""
import json
from collections.abc import Callable
from pathlib import Path

REVISAR = "revisar"
DATOS_APROBACION = ("norma", "aprobada_por", "fecha")

REGLAS: dict[str, dict] = json.loads(Path(__file__).with_name("reglas.json").read_text(encoding="utf-8"))
# Un evaluador por regla: recibe los datos del circuito o tablero y devuelve el resultado.
EVALUADORES: dict[str, Callable[[dict], str]] = {}


def aprobada(regla: dict) -> bool:
    return regla.get("estado") == "aprobada" and all(regla.get(k) for k in DATOS_APROBACION)


def evaluar(regla_id: str, datos: dict, reglas: dict | None = None, evaluadores: dict | None = None) -> str:
    """Resultado de la regla. Una regla que no existe es un error (KeyError)."""
    regla = (REGLAS if reglas is None else reglas)[regla_id]
    evaluador = (EVALUADORES if evaluadores is None else evaluadores).get(regla_id)
    if not aprobada(regla) or evaluador is None:
        return REVISAR
    return evaluador(datos)
