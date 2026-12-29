# Electricos

Borradores de planos eléctricos para viviendas unifamiliares en Costa Rica. Un ingeniero siempre los revisa y corrige.

**Estado: fase 1.** Se suben planos y se obtiene un reporte de diagnóstico. Todavía no diseña ni calcula nada.

- [Plan](docs/plan.md)
- [Fase 1: qué hace, resultados y limitaciones](docs/fase-1.md)
- [Despliegue y uso local](docs/despliegue.md)
- [Decisiones técnicas](docs/decisiones.md)
- [Preguntas para los ingenieros](docs/preguntas-ingenieros.md)
- [Esquema del proyecto](esquema/proyecto.schema.json) y [ejemplo sintético](esquema/ejemplos/proyecto_sintetico.json)
- [Revisión de autocad-claude-skills](docs/revision-autocad-claude-skills.md)

```bash
uv sync --extra dev
uv run pytest                              # necesita Postgres instalado
uv run electricos diagnosticar plano.dxf   # reporte sin servidor
```

Las pruebas omitidas (`skipped`) son casos que esperan la aprobación de un ingeniero, no casos correctos.
Todas las plantas de prueba son sintéticas. Los planos reales nunca se suben a este repositorio.

Incluye código MIT de terceros: ver [ORIGEN.md](terceros/autocad-claude-skills/ORIGEN.md).
