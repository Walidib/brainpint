# brainpint

A live, web-based pub quiz: a host sets up a timed multiple-choice quiz, players join on their phones with a short code (nickname only, no account), a big screen shows questions, countdown and leaderboard. Built as a showcase product (multi-user, Stripe in **test mode only**) and as hands-on practice for AWS DVA-C03 (exam week ending 29 Jan 2027).

## Architecture

Three parts share one set of game rules. Every outside dependency sits behind an interface (ports and adapters) so local and AWS versions swap without touching the rules.

| Part | Owns |
|---|---|
| `packages/game_core/` | Pure, typed Python, no framework: game state machine (lobby → question open → question closed → finished), answer checking, scoring, leaderboard. Receives inputs, returns new state + events. Also the ports (Protocols), their in-memory adapters, and `GameService`, which joins the two. |
| `packages/adapters/` | The real adapters for the ports, shared by the services: the Redis game store, event stream and game alarms, and the JSON they use. |
| `services/platform/` | Django: hosts/accounts, question packs (draft → review → published), quiz builder, game history, billing, admin. PostgreSQL. Publishes `game.created`, consumes `game.finished`. |
| `services/game_api/` | FastAPI: join (signed short-lived player token), current state, submit answer; later WebSockets. Publishes `answer.submitted`. |
| `services/workers/` | Event consumers, game runner, Lambda handlers. |
| `frontend/player/` | Small TypeScript player client (countdown, answer buttons), built with esbuild. |
| `deploy/helm/` | Local Kubernetes chart (Docker Desktop). |
| `infra/cdk/` | AWS CDK in Python (dev and prod stacks). |
| `loadtests/` | Locust scenarios. |
| `docs/adr/` | One short decision record per choice. |

### Ports and adapters

| Port | Tests | Local | AWS |
|---|---|---|---|
| Event bus | in memory | Kafka (Redpanda/Strimzi) | SQS + EventBridge |
| Game state store | in memory | Redis | DynamoDB (TTL) |
| Game runner (timers) | fake clock | asyncio task | Step Functions Standard |
| Broadcaster | no-op (polling) | FastAPI WS + Redis pub/sub | API Gateway WebSocket API |
| Question generator | fake | Bedrock / fake | Bedrock + Guardrails |
| Payments | fake | Stripe test mode | Stripe test mode, webhooks via EventBridge |

## MVP scope (the line — everything else goes on the board)

Individual players, fully timer-driven, multiple choice and true/false, one point per correct answer (no speed scoring), HTMX polling every 1–2 s (WebSockets after MVP), host sign-in (Django auth locally, Cognito on AWS), free tier limits + one paid "game pass" via Stripe Checkout in test mode. Design the data model as organisation → venues → hosts → events from the start.

Front end: Django templates + HTMX; TypeScript only for the player screen.

## Standards

- uv workspace, one repo.
- `ruff`, `mypy --strict`, pre-commit with gitleaks.
- PEP 8 throughout: code lines up to 99 characters, comments and docstrings wrapped at 72 (ruff `W505`). Comments are full sentences.
- Every module, class and function (tests included) has a Google-style docstring (PEP 257) that states types: `Args:` as `name (type): ...`, `Returns:` / `Yields:` as `type: ...`, `Raises:` for each exception, and `Attributes:` on classes. ruff checks the structure (`D`, Google convention); the types in the text are on us to keep in step with the annotations.
- pytest against real PostgreSQL; Hypothesis for the game core.
- GitHub Actions: lint, types, tests on every PR. Main branch is `develop`.
- Write an ADR in `docs/adr/` for each significant decision (especially cost decisions).

## Rules

- AWS idle cost under £5/month: no NAT gateway, no load balancer, no EKS/MSK in the MVP. Never make the database public.
- Kubernetes and Kafka run locally only.
- Stripe test mode only, with a visible "demo, no real payments" notice; always verify webhook signatures; idempotent webhook handling.
- Personal data: players are nicknames only, game data expires, no personal data in logs or the repo.
