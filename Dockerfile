# Una imagen para web y worker; cambia el comando.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
RUN pip install --no-cache-dir uv==0.9.*
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra servidor --no-install-project --no-cache
COPY src/ src/
RUN uv sync --frozen --no-dev --extra servidor --no-editable --no-cache
COPY --from=web /web/dist /app/web
ENV PATH="/app/.venv/bin:$PATH" ELECTRICOS_WEB=/app/web PYTHONUNBUFFERED=1 PORT=8000 HOME=/tmp
RUN useradd --system --no-create-home electricos
USER electricos
CMD ["sh", "-c", "exec uvicorn --factory electricos.api.app:app --host 0.0.0.0 --port $PORT --no-server-header"]
