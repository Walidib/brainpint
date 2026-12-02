# 0003: Polling before WebSockets

- **Status:** Accepted
- **Date:** 2026-12-02
- **Task:** BP-003

## Context

Phones and the big screen need to see changes quickly: a new question,
the countdown, the answer reveal, the leaderboard. Pushing changes over
WebSockets is the usual answer, but it brings a lot of extra work:
locally, FastAPI WebSockets with Redis pub/sub across pods; on AWS, an
API Gateway WebSocket API, a DynamoDB table of connection IDs, fan-out
and reconnect logic. The MVP has to ship within the 9-week plan.

## Options

1. **WebSockets from the start.** Instant updates and fewer requests, but
   it puts the hardest infrastructure on the critical path.
2. **HTMX polling every 1–2 seconds.** Each client asks the game API for
   the current view. Stateless, works with plain HTTP and Lambda, and
   easy to test and load-test.

## Decision

Option 2 for the MVP. The broadcaster port has a no-op adapter, so
adding WebSockets later (BP-110 locally, BP-111 on AWS) is a new adapter,
not a rewrite.

## Consequences

- Changes reach players up to 1–2 seconds late. This does not affect
  fairness: deadlines are set and checked on the server by the game core,
  and the countdown on screen counts down to the deadline the server
  sent, not to when the poll arrived.
- Every view carries a `version`, so the client updates and announces a
  change to screen readers once, not on every poll.
- More requests: 30 players polling once a second for a 20-minute game
  is about 36,000 requests, which costs a few cents at API Gateway HTTP
  API prices. The game API must keep each poll cheap (one read from the
  state store, no database).
- The polling baseline gives BP-110 something to measure WebSockets
  against in the load tests.
- **Cost:** a few cents per game at demo scale, nothing at idle.
- **Revisit when:** the MVP is out (planned in BP-110 and BP-111), or a
  load test shows polling is too slow or too costly for the target
  number of players.
