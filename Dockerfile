# The built interface is the same everywhere, so other platforms need no emulated build.
FROM --platform=$BUILDPLATFORM node:26-alpine AS interface
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/tsconfig.json frontend/vite.config.ts frontend/index.html ./
COPY frontend/public ./public
COPY frontend/src ./src
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /usr/local/bin/uv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
ARG INSTALL_SOLVER=false
RUN if [ "$INSTALL_SOLVER" = "true" ]; then uv sync --frozen --no-dev --extra solver; else uv sync --frozen --no-dev; fi
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY backend/app ./app
COPY --from=interface /app/dist ./web
# "docker run --rm <image> setup | tar -xz" unpacks an installation. The release puts kredenz.tar.gz here
# (.github/bundle.sh); a build from source has none, and .env.example only keeps this COPY from failing then.
COPY .env.example kredenz.tar.g[z] ./setup/
RUN printf '#!/bin/sh\nexec cat /app/setup/kredenz.tar.gz\n' > /usr/local/bin/setup && chmod 755 /usr/local/bin/setup
ENV KREDENZ_WEB_DIR=/app/web
RUN useradd --uid 10001 --create-home kredenz && mkdir -p /data && chown kredenz:kredenz /data
USER kredenz
EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
