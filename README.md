# Electricos

Planos eléctricos en DXF, para sistemas de 120/240 V, siempre sujetos a la revisión de un ingeniero.

**Estado: fase 0.** Hay dibujo del unifilar, reglas en "revisar" y casos de prueba. El cálculo todavía no existe:
espera la norma y los resultados aprobados. Ver [docs/fase-0-referencia.md](docs/fase-0-referencia.md).

```bash
pip install -e ".[dev]"
pytest
```

Las pruebas omitidas (`skipped`) son casos pendientes de aprobación, no casos correctos.

Incluye código MIT de terceros: ver [terceros/autocad-claude-skills/ORIGEN.md](terceros/autocad-claude-skills/ORIGEN.md).
