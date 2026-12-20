# Stage 1: Build Telegram Mini App (React + TS + MapLibre GL JS)
FROM node:22-alpine AS frontend
WORKDIR /app/webapp

RUN corepack enable

COPY webapp/package.json webapp/pnpm-lock.yaml* ./
RUN if [ -f pnpm-lock.yaml ]; then pnpm install --frozen-lockfile; else pnpm install; fi

COPY webapp/ ./
RUN pnpm run build

# Stage 2: Python backend + bot + baked Natural Earth CC0 assets
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    GEO_DATA_DIR=/app/assets/geo \
    FONTS_DIR=/app/assets/fonts \
    DB_PATH=/data/lifemap.db

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

COPY pyproject.toml uv.lock* ./
RUN if [ -f uv.lock ]; then uv sync --no-dev --frozen --no-install-project; else uv sync --no-dev --no-install-project; fi

COPY scripts/ ./scripts/
COPY backend/ ./backend/
COPY --from=frontend /app/webapp/dist ./webapp/dist

# Bake Natural Earth CC0-1.0 offline GIS datasets and Cyrillic fonts into the image
# (separate from /data so a Railway Volume mounted at /data never shadows them).
RUN /app/.venv/bin/python scripts/fetch_geodata.py && rm -rf /app/.cache

RUN mkdir -p /data

EXPOSE 8000

CMD ["sh", "-c", "exec /app/.venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
