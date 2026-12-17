# 0013: Games live in Redis, and Django opens them

- **Status:** Accepted
- **Date:** 2026-12-17
- **Task:** BP-030

## Context

Starting a game joins the two halves of brainpint. Django knows the
quiz; the game API and the game runner play the game. We need to decide
where a live game is kept, how they all share the code that reaches it,
and what Django keeps for itself.

## Decision

**The live game is in Redis; a record is in PostgreSQL.** Redis holds
the whole game as JSON beside its version, and a key from its code to
its ID. PostgreSQL holds only what should last: whose game it was, of
which quiz, where and when. Nicknames never reach it.

**Everything in Redis expires.** A game goes 24 hours after its last
change, and an event 24 hours after it was published. That is long
enough for any quiz night, and keeps nicknames no longer than needed.

**Lua scripts check and save in one step.** ADR 0012 refuses a save if
someone else saved first. Redis runs a script without interruption, so
this needs no locks. `WATCH` and `MULTI` would work too, with more round
trips.

**Events go to a Redis stream,** not publish/subscribe, which forgets an
event if nobody is listening at that moment. Kafka takes over in BP-041.

**One shared package, `packages/adapters`.** ADRs 0002 and 0012 put the
real adapters in the services. Django, the game API and the workers all
need this one, and three copies would drift apart. `game_core` still
does no I/O.

**Django writes the game itself,** through `async_to_sync`, rather than
asking the game API. That saves a network call and a way to fail. The
record is undone if Redis can't be reached.

**Codes are five characters, with no vowels and no look-alikes.** That
gives 3.2 million codes. Only one live game can have a code, and it can
be used again once that game has gone.

**"Start" opens the lobby only.** The first question waits until the
host says so, as players need time to join.

## Consequences

- A lost Redis means lost live games. We accept that: a game lasts an
  evening, and its quiz is safe in PostgreSQL.
- If Redis accepts the game but the event fails, or PostgreSQL then
  fails to commit, a game is left in Redis without a record. Nobody has
  seen its code, and it expires within a day.
- Someone could guess codes, as there are only 3.2 million. A guess
  only lets them join with a nickname, but the join endpoint (BP-031)
  will need a rate limit.
- The QR code opens `/join/<code>` at the address the host is using.
  That page comes in BP-035. A phone can't open `localhost`.
- **Cost:** none locally. On AWS, DynamoDB replaces Redis, so there is
  no ElastiCache to pay for.
- **Revisit when:** a game's JSON grows large enough to slow down
  saving (BP-042 will measure it).
