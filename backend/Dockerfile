FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
ARG INSTALL_SOLVER=false
RUN if [ "$INSTALL_SOLVER" = "true" ]; then uv sync --frozen --no-dev --extra solver; else uv sync --frozen --no-dev; fi
COPY alembic.ini ./
COPY migrations ./migrations
COPY app ./app
RUN useradd --uid 10001 --create-home kredenz && mkdir -p /data && chown kredenz:kredenz /data
USER kredenz
CMD ["/app/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
