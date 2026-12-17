# 0015: Game timers are alarms in Redis, watched by a worker

- **Status:** Accepted
- **Date:** 2026-12-17
- **Task:** BP-033

## Context

A game has to move on by itself: show a question, wait, close it, show
the answer, ask the next. The game core says when (`next_deadline`) and
what (`Tick`), but something must watch the clock. The time can change
while it waits, because a question closes early once everyone has
answered, and it is the game API that hears the answers.

## Options

1. **One asyncio timer for each game, in the worker's memory.** Exact,
   but a restart loses every timer, two workers would need to share out
   the games, and the game API would need a way to tell the right one.
2. **Alarms in Redis, looked at often.** A sorted set holds each game's
   next wake-up time. Anything that changes a game sets its alarm, and
   any worker can wake any game.
3. **A delayed job queue,** such as Celery. It does more than we need,
   and changing a job's time is awkward.

## Decision

Option 2, as a `GameRunner` adapter. `services/workers` looks four times
a second.

**An alarm that is picked up is put back by 5 seconds, not removed.**
Waking a game sets its next alarm. If the worker dies first, the game is
picked up again. Waking a game twice is harmless, because an early tick
changes nothing, and the version check (ADR 0012) lets only one change
through.

**An alarm remembers the version of the game that set it,** and an older
one is ignored. Two changes can arrive in the wrong order, and an old
alarm would close a question late.

**The worker shows it is alive by touching a file** after each look that
worked. It has no web server for a health check to ask, and adding one
only for that would be more to run.

**Errors are logged by kind only.** Their text can hold nicknames.

**The host begins the game from the lobby page.** BP-034 can move the
button to the big screen.

## Consequences

- A restart or a deploy delays a game by 5 seconds at most once the new
  worker is up. Players still get their full time on the next question,
  as each phase is timed from when it really began.
- Several workers can run at once, for safety or for load.
- Phases last up to a quarter of a second longer than they should.
  Phones poll every second or two, so nobody will notice.
- The worker's clock and the game API's should agree. Servers keep
  theirs in step, and the rules refuse late answers whatever the worker
  does.
- If Redis fails between saving a game's first round and setting its
  alarm, that game stays in the round's intro, and the host must start
  another. Later phases mend themselves, as their last alarm was only
  put back.
- **Cost:** none locally. On AWS, Step Functions waits instead (BP-065),
  so no worker runs while nobody is playing. Its Standard workflows
  charge for each step.
- **Revisit when:** one worker can't wake every game in time. It takes
  at most 100 at each look.
