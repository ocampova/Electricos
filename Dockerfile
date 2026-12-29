# Una imagen para web y worker; cambia el comando.
FROM node:22-slim AS web
RUN npm install --prefix /fuentes --no-save dejavu-fonts-ttf@2.37.3
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
# Sin fuentes, ezdxf no puede medir los textos.
COPY --from=web /fuentes/node_modules/dejavu-fonts-ttf/ttf /usr/share/fonts/truetype/dejavu
COPY --from=web /fuentes/node_modules/dejavu-fonts-ttf/LICENSE /usr/share/fonts/truetype/dejavu/
RUN pip install --no-cache-dir uv==0.9.*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra servidor --no-install-project --no-cache
COPY src/ src/
RUN uv sync --frozen --no-dev --extra servidor --no-editable --no-cache
COPY --from=web /web/dist /app/web
ENV PATH="/app/.venv/bin:$PATH" ELECTRICOS_WEB=/app/web PYTHONUNBUFFERED=1 PORT=8000
RUN useradd --system --create-home electricos
USER electricos
# Si falta una dependencia, falla aquí y no en producción.
RUN python -c "import electricos.api.app, electricos.flujo.trabajos, electricos.mcp_servidor, electricos.ingest.dibujo, electricos.extract.control, boto3; from electricos.extract.mapeo import cargar; cargar()"
CMD ["sh", "-c", "exec uvicorn --factory electricos.api.app:app --host 0.0.0.0 --port $PORT --no-server-header"]
