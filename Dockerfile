# syntax=docker/dockerfile:1
# Multi-stage image: download lexical sources + seed SQLite during build,
# keep the final runtime image free of raw third-party dumps.

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH" \
    SPRACHAPP_DATABASE_URL=sqlite:///./data/app.db \
    HOWNET_DATA_DIR=./data/hownet \
    HSK_GRAMMAR_DIR=./data/hsk_grammar \
    SUBTLEX_PATH=./data/subtlex/subtlexch131210.zip \
    SPRACHAPP_LOG_LEVEL=INFO

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock README.md ./
COPY alembic.ini ./
COPY src ./src
COPY docker/fetch-lexical-data.sh docker/seed-database.sh ./docker/

RUN chmod +x docker/fetch-lexical-data.sh docker/seed-database.sh

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

RUN ./docker/fetch-lexical-data.sh /app \
    && ./docker/seed-database.sh /app \
    && mkdir -p /opt/sprachapp/seed \
    && cp /app/data/app.db /opt/sprachapp/seed/app.db \
    && rm -rf /app/data/hownet /app/data/subtlex /app/data/hsk_grammar /app/data/.download-tmp

FROM python:3.12-slim-bookworm AS runtime

WORKDIR /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SPRACHAPP_DATA_DIR=/app/data \
    SPRACHAPP_SEED_DB=/opt/sprachapp/seed/app.db \
    SPRACHAPP_DATABASE_URL=sqlite:////app/data/app.db \
    HOWNET_DATA_DIR=/app/data/hownet \
    HSK_GRAMMAR_DIR=/app/data/hsk_grammar \
    ANKI_CONNECT_URL=http://host.docker.internal:8765 \
    SPRACHAPP_LOG_LEVEL=INFO

COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/src /app/src
COPY --from=builder /app/pyproject.toml /app/README.md /app/alembic.ini ./
COPY --from=builder /opt/sprachapp/seed/app.db /opt/sprachapp/seed/app.db
COPY docker/entrypoint.sh /usr/local/bin/sprachapp-entrypoint

RUN chmod +x /usr/local/bin/sprachapp-entrypoint \
    && mkdir -p /app/data \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin sprachapp \
    && chown -R sprachapp:sprachapp /app /opt/sprachapp

USER sprachapp

VOLUME ["/app/data"]
ENTRYPOINT ["sprachapp-entrypoint"]
CMD ["sprachapp-mcp"]
