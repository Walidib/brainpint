# brainpint

Real-time pub quiz on your phone. Django + FastAPI, serverless on AWS with CDK, Kafka and Kubernetes locally.

A host sets up a timed multiple-choice quiz and shares a code; friends join on their phones with a nickname, while a big screen shows the questions, countdown and leaderboard.

## Repository layout

One repository, one [uv](https://docs.astral.sh/uv/) workspace:

| Path | What it is |
|---|---|
| `packages/game_core/` | The game rules in plain, typed Python, with no framework |
| `packages/adapters/` | Redis (later Kafka and AWS) behind the game core's interfaces, shared by the services |
| `services/platform/` | Django: hosts, question bank, quiz builder, game history, billing, admin |
| `services/game_api/` | FastAPI: joining a game, the current state, answers |
| `services/workers/` | The game runner and event consumers |
| `frontend/player/` | The small TypeScript player client |
| `deploy/helm/` | Helm chart for local Kubernetes |
| `infra/cdk/` | AWS infrastructure as a CDK app |
| `loadtests/` | Locust scenarios and results |
| `docs/` | The backlog, decision records (`docs/adr/`) and the AWS set-up (`aws-setup.md`) |

## Running it locally

You need [uv](https://docs.astral.sh/uv/) and Docker, and [Node](https://nodejs.org/) 24 or later to work on the player page outside Docker. Python 3.14 is pinned in `.python-version`; uv installs it if it's missing.

Locally the site is served as `brainpint.local`. Map it to your machine once by adding these two lines to `/etc/hosts` (for example with `sudo nano /etc/hosts`). macOS uses `.local` for Bonjour, so add both lines: with only the IPv4 one, each lookup can hang for about five seconds.

```text
127.0.0.1   brainpint.local
::1         brainpint.local
```

```bash
uv sync                         # install every workspace member and the dev tools
uv run pre-commit install       # run ruff, mypy and gitleaks on each commit
docker compose up --build       # PostgreSQL, Redis, the platform and its results worker, the game API and the game runner
```

Each service answers a health check:

- Platform (Django): <http://brainpint.local:8080/healthz>
- Game API (FastAPI): <http://brainpint.local:8081/healthz>
- Players join at <http://brainpint.local:8081/join>
- Game runner and results worker: they have no web address, so `docker compose ps` shows their health

To work on the apps with auto-reload, start only the databases and run the apps with uv. They are then at <http://brainpint.local:8000> and <http://brainpint.local:8001>:

```bash
docker compose up -d postgres redis
uv run services/platform/manage.py runserver
uv run uvicorn game_api.main:create_app --factory --reload --port 8001
uv run python -m workers.game_runner    # moves games on when their timers run out
uv run services/platform/manage.py record_results   # saves each game's results when it ends
```

The game API also sends phones the player page, which has to be built first (Docker does this by itself). From `frontend/player`:

```bash
npm ci --ignore-scripts   # install TypeScript and esbuild
npm run build             # or npm run watch, to build again after each change
```

To play on a real phone, set `GAME_API_HOST` and `PLAYER_URL` as `.env.example` explains.

Settings come from environment variables; the defaults match Docker Compose, so a `.env` file is optional. See `.env.example` for the full list.

## Checks

```bash
uv run pre-commit run --all-files   # ruff, ruff format, mypy --strict, gitleaks, file checks
uv run pytest --cov                 # tests against the Compose PostgreSQL and Redis
```

And for the player page, from `frontend/player`:

```bash
npm run check && npm test           # strict types, then the tests
```

CI runs the same checks, the tests and a Docker Compose health check on every pull request into `develop` or `main`.

## Planning

The work is tracked in [`docs/backlog.md`](docs/backlog.md) and on the GitHub project board; `scripts/create_issues.py` turns the backlog into issues.
