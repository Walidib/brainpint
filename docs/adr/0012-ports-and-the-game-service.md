# 0012: The ports, and one service that plays stored games

- **Status:** Accepted; where adapters live superseded by 0013
- **Date:** 2026-12-14
- **Task:** BP-023

## Context

ADR 0002 chose ports and adapters and named six ports. Writing them
raises four questions. Where do they live? Are they async? What happens
when two players answer at the same moment? And who does the loading,
saving, publishing and timing around the rules, when the game API, the
game runner and later Lambda all need it?

## Decision

**In `game_core`.** `game_core.ports` has the six Protocols and
`game_core.memory` a version of each that needs nothing installed. Both
are plain Python, so the package still imports no framework or I/O
library, and a test now checks that against a short list of allowed
modules. Real adapters live in the services, as ADR 0002 says.

**Async while a game is played, plain otherwise.** The store, event bus,
runner and broadcaster are async, as the game API already uses the async
Redis client. Payments and the question generator are called by Django,
so they are ordinary functions. Django starts a game through
`async_to_sync`.

**Saves check the version.** `save(state, replacing=version)` fails if
the stored version isn't the one that was loaded, and the input is then
applied again to the newer game. The alternatives were a lock per game,
which has to expire safely if its holder dies, and saving answers apart
from the game, which every adapter would have to put back together.
Redis and DynamoDB can both do the check and the save in one step.

**One `GameService`.** It loads, applies, saves, sets the next alarm,
then publishes and broadcasts. The alarm is set before anything is
published, so a game goes on even if the event bus is down. Alarms carry
the game's version, because two calls can arrive in the wrong order and
an old alarm would close a question late.

**Contract tests.** Each store and event bus must pass the same tests,
written once in `adapter_contracts.py`.

The event bus port only publishes. Receiving is too different between a
Kafka consumer group and a Lambda fed by SQS to share an interface.

## Consequences

- The game core's tests play through `GameService` on the in-memory
  adapters, so the rules and the joins are tested together, in seconds.
- Events are delivered at least once by the real buses, so consumers
  must ignore a repeated `key`.
- If a process dies after saving and before publishing, those events are
  lost. Players aren't affected, as screens read the state, but a lost
  `game.finished` would leave a game out of the host's history. We
  accept that for the MVP; saving events with the state (an outbox)
  would fix it.
- When many answers arrive at once, some are applied more than once. It
  waits for a random moment, up to 20 ms, before each new attempt, or
  two servers could fall into step and one lose every time. The Redis
  store does the waiting, as the core has no clock. It gives up after 50 attempts, which the load test (BP-042)
  should check is plenty.
- **Cost:** none. On DynamoDB a refused save still uses a write.
- **Revisit when:** load tests show answers failing or retrying too
  much, or results go missing from the history.
