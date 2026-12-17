# syntax=docker/dockerfile:1
# Build from the repository root: docker build -f services/workers/Dockerfile .

# ---- builder: install the workers and their dependencies into /app/.venv ----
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
    uv sync --locked --no-dev --package brainpint-workers --no-install-workspace

COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --package brainpint-workers --no-editable


# ---- runtime: small image with only the virtual environment, run as non-root ----
FROM python:3.14-slim AS runtime

RUN groupadd --system app && useradd --system --gid app --no-create-home app

COPY --from=builder --chown=app:app /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER app
WORKDIR /app

# The worker has no port to check, so it keeps a file fresh instead.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-m", "workers.health"]

CMD ["python", "-m", "workers.game_runner"]
