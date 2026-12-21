# 0018: A worker saves each game's results; nicknames go after 90 days

- **Status:** Accepted
- **Date:** 2026-12-17
- **Tasks:** BP-037

## Context

A game lives in Redis and is gone a day after it ends. Hosts want to
look back at their games, so the results have to reach PostgreSQL. The
game core already announces `game.finished`, with the final leaderboard,
and `game.cancelled`, on the Redis stream (ADR 0013). Nothing read them
yet.

Nicknames can be people's real names, and CLAUDE.md says game data
expires.

## Options

1. **Save when someone looks.** Django saves the results the first time
   the big screen or the history page sees a finished game. Nothing new
   to run, but a game nobody looks at within a day is lost.
2. **A worker reads the stream.** A small process saves each game as it
   ends, whoever is watching.

## Decision

Option 2. `manage.py record_results` runs in its own container, from
the platform's image, as Django owns the tables.

**It reads as a consumer group,** `platform-results`, so several workers
could share the work, and another consumer would get every event too.
An event is confirmed only once it is saved. If a worker stops halfway,
the event is handed out again a minute later.

**Saving twice changes nothing.** The game's row is locked, and a game
that has an outcome is left alone. The first ending saved wins.

**A new group starts from the oldest event kept,** so games that ended
before the worker first started are saved too. The stream expires after
a quiet day, and its group with it; the worker makes them again.

**Trouble is waited out.** If Redis or the database can't be reached,
or hasn't been migrated, the worker says so once, and keeps trying. Its
health check fails meanwhile. An event that can't be read is skipped,
or it would come back for ever.

**Leaderboards are kept for 90 days.** Once a day the worker deletes the
standings of games that ended longer ago. The game's title, date,
venue, number of players and top score stay.

**Games ended early are listed,** marked so. `game.cancelled` carries no
standings, so they have none.

## Consequences

- One more process to run locally, and one more container.
- The history shows a game a few seconds after its last question, not
  at once.
- A game that ended while its stream was lost, for example if Redis
  lost its data, is never recorded. It shows nowhere in the history.
- On AWS the worker becomes a Lambda fed by SQS from EventBridge, and
  the daily clean-up an EventBridge schedule. The saving code stays the
  same.
- **Cost:** none locally. On AWS, one Lambda call per finished game and
  one a day, well inside the free tier.
- **Revisit when:** Kafka arrives in BP-041 (a consumer group there
  too), or when hosts ask to keep leaderboards longer, which would need
  players to be told.
