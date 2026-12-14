# 0011: Three seconds to change an answer before a question closes early

- **Status:** Accepted
- **Date:** 2026-12-14
- **Task:** BP-020

## Context

The game core design (BP-002) made two promises that clash. A player
may change their answer until their deadline, because a mistaken tap is
easy to make, above all with a screen reader. And a question closes as
soon as everyone has answered, so the game keeps moving. Together they
mean the last player to answer can never correct a mistake.

## Options

1. **Close 3 seconds after the latest answer,** once everyone has
   answered. A short wait on each question; everyone can fix a slip.
2. **Close at once.** The fastest game, but the last player has no
   second chance, and slower players are the likeliest to be last.
3. **Always wait for the deadline.** The full time to change an
   answer, but every question takes its full length.

There is a second question: what if somebody never answers? Waiting for
the last deadline can mean waiting for nobody. With a 20 second
question, a player with 200% extra time who has already answered, and
another who has left, the room would sit through 40 spare seconds.

## Decision

Option 1, waiting only for players who still need time. A question waits
for each player who hasn't answered until their own deadline, and for 3
seconds after the latest answer, but never past the last player's
deadline. `next_deadline()` gives the result. Changing an answer starts
the 3 seconds again; sending the same answer again doesn't. Someone
joining in that time is waited for, up to their own deadline. No answer
is accepted after the closing time, even if the runner's tick is late.
The 3 seconds are a constant in the core (`CHANGE_OF_MIND`), not a
setting.

In host pacing nothing is timed, so the question stays open until the
host closes it, even when everyone has answered.

## Consequences

- The runner must ask `next_deadline()` again after every accepted
  input, as an answer can bring the closing time forward or push it
  back.
- A player who keeps switching answers can hold a question open, but
  never past the last deadline.
- A player who hasn't answered always has their full time, including
  extra time. Once they have answered, they can change it only until
  the question closes, which may be before their own deadline.
- A player who has left still holds the question open until their
  deadline, as the core can't tell that they have gone.
- **Cost:** none.
- **Revisit when:** playtests show 3 seconds feels slow or too short,
  or disconnected players can be detected.
