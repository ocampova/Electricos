"""Carga, validación y comparación de los casos de `tests/casos/`."""
import json
from pathlib import Path

import pytest

DATOS_APROBACION = ("ingeniero", "fecha", "norma")


def cargar():
    return [caso for ruta in sorted((Path(__file__).parent / "casos").glob("*.json"))
            for caso in json.loads(ruta.read_text(encoding="utf-8"))]


def nulos(valor, ruta=""):
    if isinstance(valor, dict):
        return [r for k, v in valor.items() for r in nulos(v, f"{ruta}.{k}".lstrip("."))]
    if isinstance(valor, list):
        return [r for i, v in enumerate(valor) for r in nulos(v, f"{ruta}[{i}]")]
    return [ruta] if valor is None else []


def sin_confirmar(valor, ruta=""):
    """Datos de entrada que el ingeniero todavía no confirmó. Los demás `null` son válidos."""
    if isinstance(valor, list):
        return [r for i, v in enumerate(valor) for r in sin_confirmar(v, f"{ruta}[{i}]")]
    if not isinstance(valor, dict):
        return []
    if "origen" in valor and "estado" in valor:
        return [] if valor["estado"] == "confirmado" and valor["valor"] is not None else [ruta]
    return [r for k, v in valor.items() for r in sin_confirmar(v, f"{ruta}.{k}")]


def errores(caso) -> list[str]:
    """Un caso aprobado debe estar completo; uno pendiente no puede llevar datos de aprobación."""
    aprobacion = caso["aprobacion"]
    faltan = [k for k in DATOS_APROBACION if not aprobacion.get(k)]
    if aprobacion["estado"] == "aprobado":
        return [f"falta aprobacion.{k}" for k in faltan] + [
            f"sin valor: {r}" for r in nulos(caso["esperado"], "esperado")] + [
            f"sin confirmar: {r}" for r in sin_confirmar(caso["entrada"], "entrada")]
    if aprobacion["estado"] == "pendiente":
        return [] if len(faltan) == len(DATOS_APROBACION) else ["caso pendiente con datos de aprobación"]
    return [f"estado no válido: {aprobacion['estado']}"]


def comparar(obtenido, esperado, ruta=""):
    """Decimales con tolerancia de 0,5 %; enteros, textos y sí/no exactos."""
    if isinstance(esperado, dict):
        for k, v in esperado.items():
            assert k in obtenido, f"falta {ruta}{k}"
            comparar(obtenido[k], v, f"{ruta}{k}.")
    elif isinstance(esperado, float):
        assert obtenido == pytest.approx(esperado, rel=0.005), ruta
    else:
        assert obtenido == esperado, ruta
