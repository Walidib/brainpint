# syntax=docker/dockerfile:1
# Build from the repository root: docker build -f services/platform/Dockerfile .

# ---- builder: install the platform and its dependencies into /app/.venv ----
FROM python:3.14-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Dependencies first, so this layer is cached until uv.lock changes. uv needs
# every workspace member's pyproject.toml to read the workspace.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=packages/game_core/pyproject.toml,target=packages/game_core/pyproject.toml \
    --mount=type=bind,source=packages/adapters/pyproject.toml,target=packages/adapters/pyproject.toml \
    --mount=type=bind,source=services/platform/pyproject.toml,target=services/platform/pyproject.toml \
    --mount=type=bind,source=services/game_api/pyproject.toml,target=services/game_api/pyproject.toml \
    --mount=type=bind,source=services/workers/pyproject.toml,target=services/workers/pyproject.toml \
    uv sync --locked --no-dev --package brainpint-platform --no-install-workspace

COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --package brainpint-platform --no-editable

# Gather every app's static files (the admin's CSS and JS, ours) into
# one folder for WhiteNoise to serve. Settings load without a database
# or secrets outside production, so this needs neither.
RUN DJANGO_SETTINGS_MODULE=brainpint_platform.settings DJANGO_STATIC_ROOT=/app/staticfiles \
    /app/.venv/bin/python -m django collectstatic --noinput


# ---- runtime: small image with only the virtual environment, run as non-root ----
FROM python:3.14-slim AS runtime

RUN groupadd --system app && useradd --system --gid app --no-create-home app

COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --from=builder --chown=app:app /app/staticfiles /app/staticfiles

ENV PATH="/app/.venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=brainpint_platform.settings \
    DJANGO_STATIC_ROOT=/app/staticfiles \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER app
WORKDIR /app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]

CMD ["gunicorn", "brainpint_platform.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--access-logfile", "-"]
