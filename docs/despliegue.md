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
| `ELECTRICOS_INVITACION_INICIAL` | Solo en `web` y solo para crear la primera cuenta |
| `ELECTRICOS_CLAVE_WORKER` | Solo en `web`: 24 caracteres al azar o más. Al desplegar, activa el rol `electricos_worker` de la base |
| `ELECTRICOS_MAX_MB` | Opcional. Tamaño máximo por archivo, 100 por defecto |

En `worker`, `DATABASE_URL` usa el rol `electricos_worker` con esa clave. Así no puede ver cuentas ni aprobar.

### Asistente (opcional)

Son dos servicios más, sin dominio público. Sin ellos todo lo demás funciona igual.

| Servicio | Origen | Variables |
|---|---|---|
| `mcp` | La misma imagen, con el comando `electricos mcp` | `DATABASE_URL` con el usuario `electricos_mcp`, `ELECTRICOS_CLAVE_MCP` (32 caracteres o más), `PORT` |
| `hermes` | `deploy/hermes/` | `API_SERVER_KEY`, `ELECTRICOS_CLAVE_MCP`, `ELECTRICOS_MCP_URL` (`http://mcp.railway.internal:PUERTO/mcp`), `ELECTRICOS_LLM_MODELO` y la clave del proveedor, como `ANTHROPIC_API_KEY`. `ELECTRICOS_LLM_PROVEEDOR` es `anthropic` si no se indica |

En `web`, `ELECTRICOS_CLAVE_BASE_MCP` activa el rol `electricos_mcp`. En `web` y `worker`, `ELECTRICOS_HERMES_URL` (`http://hermes.railway.internal:8642`) y `ELECTRICOS_HERMES_CLAVE`, igual a `API_SERVER_KEY`. No hay que ponerle volumen a `hermes`. `ELECTRICOS_HERMES_URL` va de última: el asistente aparece en la web en cuanto existe.

Conviene referenciarlas desde cada recurso, no copiarlas. `ELECTRICOS_COOKIE_INSEGURA` es solo para uso local.

## Cuentas y equipos

No hay registro público. Cada proyecto es de un equipo y solo lo ven sus miembros.

1. **Primera cuenta:** poner en `web` la variable `ELECTRICOS_INVITACION_INICIAL` con 32 caracteres al azar o más
   (`openssl rand -hex 24`) y abrir `https://<dominio>/#/invitacion/<ese valor>`. Deja de servir en cuanto existe una
   cuenta; después conviene borrar la variable.
2. **Las demás:** en **Equipo → Invitar** se crea un enlace de un solo uso, que vence en 7 días.
   También pueden tocar **Crear cuenta** en la entrada: la persona propietaria recibe un aviso y la acepta o descarta en
   **Equipo**. Requiere el envío de correos.
3. **Más equipos:** la primera cuenta es la propietaria y puede crearlos en su página de cuenta. Queda dentro del equipo
   nuevo; si no debe ver sus proyectos, nombra a otra persona administradora y se sale.

### Clave olvidada

- **Por correo:** en la entrada, **Olvidé mi clave**. Requiere configurar el envío, y que el usuario sea un correo o que la
  persona haya confirmado uno en su cuenta. En `web`: `ELECTRICOS_CORREO_CLAVE` (clave de Resend solo para enviar) y `ELECTRICOS_CORREO_DE`
  (un remitente de un dominio verificado). El enlace usa el dominio público de Railway, o `ELECTRICOS_URL`.
- **Propietaria del sistema:** poner en `web` `ELECTRICOS_RECUPERAR_PROPIETARIO` con 32 caracteres al azar o más y
  desplegar. `https://<dominio>/#/recuperar/<ese valor>` sirve una vez, durante 24 horas. Después conviene borrar la variable.
- **Cualquiera, con la CLI de Railway:**

```bash
railway link                # proyecto electricos, servicio web
railway ssh
/app/.venv/bin/electricos reponer-clave ana
```

## Uso local

```bash
uv sync --extra dev
npm --prefix web ci && npm --prefix web run build
export DATABASE_URL=postgresql://... ELECTRICOS_ALMACEN=data/almacen ELECTRICOS_WEB=web/dist ELECTRICOS_COOKIE_INSEGURA=1
uv run electricos migrar
uv run electricos crear-usuario ana "Ana" "Mi equipo"
uv run uvicorn --factory electricos.api.app:app & uv run electricos worker
```
