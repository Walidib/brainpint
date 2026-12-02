# 0002: Ports and adapters around the game core

- **Status:** Accepted
- **Date:** 2026-12-02
- **Task:** BP-003

## Context

The same quiz has to run in three places: in tests, locally on Docker and
Kubernetes (Redis, Kafka, asyncio timers), and on AWS (DynamoDB, SQS and
EventBridge, Step Functions, API Gateway WebSockets). If the game rules
call any of these directly, they cannot be tested quickly or moved
between environments without rewriting them.

## Options

1. **Call the services directly** from the game code. Least code today,
   but every rule test needs Redis or a mocked boto3, and the AWS move
   touches the rules.
2. **Ports and adapters (hexagonal).** The core is pure Python that takes
   the state and an input and returns new state plus events. Everything
   outside is reached through a small typed interface (a port) with one
   implementation (an adapter) per environment.

## Decision

Option 2. `packages/game_core/` imports nothing from Django, FastAPI,
boto3, Redis or Kafka, and time is passed in as an input, never read from
the clock. The services own the adapters:

| Port | Tests | Local | AWS |
|---|---|---|---|
| Event bus | in memory | Kafka (Redpanda/Strimzi) | SQS + EventBridge |
| Game state store | in memory | Redis | DynamoDB (TTL) |
| Game runner (timers) | fake clock | asyncio task | Step Functions Standard |
| Broadcaster | no-op (polling) | FastAPI WS + Redis pub/sub | API Gateway WebSocket API |
| Question generator | fake | Bedrock / fake | Bedrock + Guardrails |
| Payments | fake | Stripe test mode | Stripe test mode, webhooks via EventBridge |

Ports are `typing.Protocol` classes, so adapters need no shared base
class and `mypy --strict` checks that they fit (BP-023).

## Consequences

- The rules can be tested in milliseconds with Hypothesis and a fake
  clock, against the invariants in `docs/game-core.md`.
- Swapping Redis for DynamoDB, or Kafka for SQS, is a new adapter, not a
  change to the rules; it also maps neatly onto the DVA-C03 services.
- More files and an extra layer of indirection. Each port needs a fake,
  and each adapter needs its own integration tests against the real
  service.
- We have to keep the core pure. A test that fails if `game_core`
  imports a framework or I/O library will guard this.
- **Cost:** none directly; it lets us pick the cheapest AWS adapter per
  port.
- **Revisit when:** a port only ever has one real adapter and its fake is
  never used (then the interface is not paying for itself).
