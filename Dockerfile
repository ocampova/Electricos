# Una imagen para web y worker; cambia el comando.
FROM node:22-slim AS web
RUN npm install --prefix /fuentes --no-save dejavu-fonts-ttf@2.37.3
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Lee DWG: LibreDWG (GPL-3.0) como programa aparte.
FROM node:22-slim AS convertidor
WORKDIR /convertidor
COPY convertidor/package.json convertidor/package-lock.json convertidor/dwg2dxf.mjs ./
RUN npm ci --omit=dev

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY --from=convertidor /usr/local/bin/node /usr/local/bin/node
COPY --from=convertidor /convertidor /app/convertidor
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
ENV PATH="/app/.venv/bin:$PATH" ELECTRICOS_WEB=/app/web ELECTRICOS_CONVERTIDOR=/app/convertidor PYTHONUNBUFFERED=1 PORT=8000
RUN useradd --system --create-home electricos
USER electricos
# Si falta una dependencia, falla aquí y no en producción.
RUN python -c "import electricos.api.app, electricos.flujo.trabajos, electricos.mcp_servidor, electricos.ingest.dibujo, electricos.extract.control, boto3; from electricos.extract.mapeo import cargar; cargar(); from electricos.ingest.convertidor import LibreDwg; assert LibreDwg().disponible()"
RUN node --disable-wasm-trap-handler --input-type=module -e "import m from '/app/convertidor/node_modules/@mlightcad/libredwg-web/wasm/libredwg-web.js'; await m()"
CMD ["sh", "-c", "exec uvicorn --factory electricos.api.app:app --host 0.0.0.0 --port $PORT --no-server-header"]
