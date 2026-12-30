# Electricos

Borradores de planos eléctricos para casas y edificios pequeños de apartamentos en Costa Rica. Un ingeniero siempre los revisa y corrige.

**Estado: fase 6.** De un plano arquitectónico en DWG o DXF sale un borrador eléctrico con circuitos, cuadros y unifilar. Solo se ha
probado con planos sintéticos y ninguna regla de cálculo está aprobada todavía.

- [Plan](docs/plan.md)
- Qué hace cada fase y sus limitaciones: [1](docs/fase-1.md), [2](docs/fase-2.md), [3](docs/fase-3.md), [4](docs/fase-4.md), [5](docs/fase-5.md) y [6](docs/fase-6.md)
- [Edificios pequeños de apartamentos](docs/edificios.md)
- Cómo aprende de planos ya hechos: [base de conocimiento](docs/conocimiento.md)
- [Despliegue y uso local](docs/despliegue.md)
- [Decisiones técnicas](docs/decisiones.md)
- [Preguntas para los ingenieros](docs/preguntas-ingenieros.md)
- [Esquema del proyecto](esquema/proyecto.schema.json) y [ejemplo sintético](esquema/ejemplos/proyecto_sintetico.json)
- [Revisión de autocad-claude-skills](docs/revision-autocad-claude-skills.md)

```bash
uv sync --extra dev
(cd convertidor && npm ci)                 # para abrir DWG; necesita Node
uv run pytest                              # necesita Postgres instalado
uv run electricos diagnosticar plano.dxf   # reporte sin servidor
```

Las pruebas omitidas (`skipped`) son casos que esperan la aprobación de un ingeniero, no casos correctos.
Todas las plantas de prueba son sintéticas. Los planos reales nunca se suben a este repositorio.

Incluye código MIT de terceros: ver [ORIGEN.md](terceros/autocad-claude-skills/ORIGEN.md).
