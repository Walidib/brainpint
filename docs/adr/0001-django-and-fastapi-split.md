# 0001: Django for the platform, FastAPI for the game

- **Status:** Accepted; who signs player tokens superseded by 0014
- **Date:** 2026-12-02
- **Task:** BP-003

## Context

brainpint has two very different kinds of traffic:

- **The platform:** a few hosts signing in, building question packs,
  reviewing them, paying for a game pass and looking at past games. It
  needs accounts, forms, an admin, migrations and PostgreSQL. Traffic is
  low and nothing is time-critical.
- **The game:** during a quiz, every phone asks for the current state
  every 1–2 seconds and sends answers against a countdown. Requests are
  tiny, numerous and bursty, need to be fast, and later move to
  WebSockets. They never need the host's account data.

## Options

1. **Django only.** One framework and one deploy. But the hot path would
   carry Django's request stack and ORM, and async plus WebSockets mean
   adding Channels.
2. **FastAPI only.** Fast and async everywhere. But we would rebuild
   auth, admin, forms and migrations that Django gives us for free.
3. **Split: Django for the platform, FastAPI for the game,** sharing the
   pure `game_core` package and talking through events.

## Decision

Option 3. Each framework does what it is best at, and both call the same
game rules in `packages/game_core/`, so the rules exist once.

The two services do not share database tables. The platform publishes
`game.created` and consumes `game.finished`; the game API reads and
writes the game state store (Redis locally, DynamoDB on AWS) and
publishes `answer.submitted`.

## Consequences

- The game API scales on its own and stays small enough to run well as
  Lambda functions behind API Gateway.
- The platform keeps Django's batteries: auth (Cognito on AWS later),
  admin, templates with HTMX, and migrations.
- Two services means two settings modules, two Dockerfiles, two health
  checks and an event contract to keep in step. Event names and payloads
  are documented in `docs/game-core.md`.
- A player's token is signed by the platform's secret and checked by the
  game API, so key handling has to work across both.
- **Cost:** none at idle; both run on pay-per-request Lambda on AWS.
- **Revisit when:** the game API needs data that only the platform has on
  every request (a sign the boundary is in the wrong place).
