# Hermes Agent 1.1.2, fijado por huella. Antes de subir de versión, correr tests/test_hermes.py con la nueva.
FROM nousresearch/hermes-agent@sha256:9f8dd7b15c93167a77a9fc0b72eca822d1ff35c322f5cdd0381c3bb18ca3d312
COPY config.yaml iniciar.sh /electricos/
ENV API_SERVER_ENABLED=true API_SERVER_HOST=0.0.0.0 API_SERVER_PORT=8642 ELECTRICOS_LLM_PROVEEDOR=anthropic OTEL_SDK_DISABLED=true HERMES_SKIP_CONFIG_MIGRATION=1
ENTRYPOINT ["/bin/sh", "/electricos/iniciar.sh"]
