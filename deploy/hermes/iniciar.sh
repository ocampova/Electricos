#!/bin/sh
# La configuración se repone en cada arranque: nada de lo que el agente escriba la cambia.
set -eu
: "${API_SERVER_KEY:?}" "${ELECTRICOS_LLM_MODELO:?}" "${ELECTRICOS_MCP_URL:?}" "${ELECTRICOS_CLAVE_MCP:?}"
cp /electricos/config.yaml "$HERMES_HOME/config.yaml"
exec /opt/hermes/docker/entrypoint-dispatch.sh gateway run
