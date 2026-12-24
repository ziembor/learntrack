# One image for the Python containers: backend-api, streamlit-ui, worker-sync, scheduler, db-migrator.
# Each container runs one process (its own `command:`), as UID 10001 on a read-only filesystem (ADR-19).
# Build from the repository root: docker compose -f deploy/docker-compose.yml build

FROM ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f AS uv

FROM python:3.13-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7 AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY backend ./backend
COPY app_ui ./app_ui
COPY fixtures ./fixtures
# Upload limit; Streamlit reads it from the working directory.
COPY .streamlit/config.toml ./.streamlit/config.toml
RUN uv sync --frozen --no-dev \
 && /app/.venv/bin/python -m compileall -q backend app_ui

FROM python:3.13-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7
RUN groupadd --gid 10001 app \
 && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin app
COPY --from=build --chown=root:root /app /app
WORKDIR /app
# Nothing is written outside /tmp (a tmpfs in compose): no bytecode, Streamlit's home is /tmp.
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    LEARNTRACK_DATA=api
USER 10001:10001
CMD ["uvicorn", "backend.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
