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

## Decision

Option 1. Once every player has answered, `next_deadline()` is 3
seconds after the latest answer, or the last player's deadline if that
is sooner. Changing an answer starts the 3 seconds again; sending the
same answer again doesn't. Someone joining in that time is waited for.
No answer is accepted after the closing time, even if the runner's tick
is late. The 3 seconds are a constant in the core (`CHANGE_OF_MIND`),
not a setting.

In host pacing nothing is timed, so the question stays open until the
host closes it, even when everyone has answered.

## Consequences

- The runner must ask `next_deadline()` again after every accepted
  input, as an answer can bring the closing time forward or push it
  back.
- A player who keeps switching answers can hold a question open, but
  never past the last deadline.
- The early close needs everyone to answer. If one player doesn't, the
  question waits for the last deadline, even when the only time left
  belongs to a player with extra time who has already answered.
- **Cost:** none.
- **Revisit when:** playtests show 3 seconds feels slow or too short,
  or that last kind of wait is noticeable.
