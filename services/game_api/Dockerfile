# syntax=docker/dockerfile:1
# Build from the repository root: docker build -f services/game_api/Dockerfile .

# ---- player: build the page that phones open ----
FROM node:26-alpine AS player

WORKDIR /app/frontend/player
COPY frontend/player/package.json frontend/player/package-lock.json ./
# No package needs its install script to run, so none may.
RUN npm ci --ignore-scripts

COPY frontend/player/ ./
# The page shares its colours and fonts with the big screen.
COPY services/platform/src/brainpint_platform/static /app/services/platform/src/brainpint_platform/static
RUN npm run build


# ---- builder: install the game API and its dependencies into /app/.venv ----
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
    uv sync --locked --no-dev --package brainpint-game-api --no-install-workspace

COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --package brainpint-game-api --no-editable


# ---- runtime: small image with only the virtual environment, run as non-root ----
FROM python:3.14-slim AS runtime

RUN groupadd --system app && useradd --system --gid app --no-create-home app

COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --from=player --chown=app:app /app/frontend/player/dist /app/player

ENV PATH="/app/.venv/bin:$PATH" \
    PLAYER_PAGE=/app/player \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER app
WORKDIR /app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]

# The access log would record every player's internet address, so it's off.
CMD ["uvicorn", "game_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
