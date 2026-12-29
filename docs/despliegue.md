# Despliegue en Railway

Desplegado el 2026-12-29 en un proyecto propio, región Virginia. Cada push a la rama conectada despliega
`web` y `worker`, salvo que solo cambien documentos o pruebas.

| Recurso | Configuración |
|---|---|
| Postgres | Plantilla de Railway. **Sin respaldos:** los programados exigen el plan Pro |
| Bucket | Privado |
| `web` | Este repositorio, con el `Dockerfile`. Dominio público. Salud: `/api/salud`. Antes de desplegar: `electricos migrar` |
| `worker` | La misma imagen, comando `electricos worker`. Sin dominio |

## Variables de `web` y `worker`

| Variable | Valor |
|---|---|
| `DATABASE_URL` | La URL privada de Postgres |
| `ELECTRICOS_S3_BUCKET`, `ELECTRICOS_S3_ENDPOINT`, `ELECTRICOS_S3_REGION` | Los datos del bucket |
| `ELECTRICOS_S3_ACCESS_KEY_ID`, `ELECTRICOS_S3_SECRET_ACCESS_KEY` | Las credenciales del bucket |
| `ELECTRICOS_MAX_MB` | Opcional. Tamaño máximo por archivo, 100 por defecto |

Conviene referenciarlas desde cada recurso, no copiarlas. `ELECTRICOS_COOKIE_INSEGURA` es solo para uso local.

## Primer usuario

No hay registro público. Desde una computadora con la CLI de Railway:

```bash
railway login
railway link                # proyecto electricos, servicio web
railway ssh
/app/.venv/bin/electricos crear-usuario ana "Ana Pérez"
```

Pide la clave dos veces, con 12 caracteres como mínimo.

## Uso local

```bash
uv sync --extra dev
npm --prefix web ci && npm --prefix web run build
export DATABASE_URL=postgresql://... ELECTRICOS_ALMACEN=data/almacen ELECTRICOS_WEB=web/dist ELECTRICOS_COOKIE_INSEGURA=1
uv run electricos migrar
uv run electricos crear-usuario ana "Ana"
uv run uvicorn --factory electricos.api.app:app & uv run electricos worker
```
