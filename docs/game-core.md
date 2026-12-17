# Game core design

The game core (`packages/game_core`) holds brainpint's rules in plain, typed Python. It has no framework, database, network or clock: it takes the current game state and one input, and returns either a new state with the events that happened, or a reason the input was refused. Django, FastAPI, the game runner and later the Lambda handlers all call the same functions, so a game behaves the same locally and on AWS.

This document is the design agreed in BP-002. It covers the MVP (a timed, multiple-choice game for individual players) and leaves room for what comes after it without changing the rules again: host-paced games, extra time for players who need it, rounds by category, and leagues.

## Principles

- **Pure functions.** `apply(state, input) -> Accepted(state, events) | Rejected(reason)`. Same state and input, same result, every time. No I/O, no randomness, no `datetime.now()`.
- **Time is an input.** Every input carries `at`, a time-zone-aware UTC timestamp from the adapter. The core never reads a clock, which is what makes the fake clock in tests and Step Functions' Wait states possible.
- **The core asks to be woken up.** `next_deadline(state)` says when the state next changes on its own (a question closing, a reveal ending). The runner waits until then and sends a `Tick`. A `Tick` that comes early changes nothing, so a runner can wake up as often as it likes.
- **Frozen inputs.** Questions, their order and the order of their options are fixed in the game snapshot when the game starts (shuffling happens in Django, before that). The core never shuffles.
- **Everything is immutable.** State, inputs and events are frozen dataclasses. A new state is a new object.
- **Accessible by design.** Nothing in the rules assumes a player can see the screen or answer fast. See [Accessibility](#accessibility).

## The game snapshot

Django freezes the host's quiz into a snapshot when the host starts a game, and writes it to the game state store with the `game.created` event (BP-030). The core treats it as read-only.

| Field | Type | Notes |
|---|---|---|
| `game_id` | `str` | Opaque ID, also the event bus partition key |
| `code` | `str` | The short code players type to join |
| `rounds` | `tuple[Round, ...]` | At least one round, played in order |
| `settings` | `GameSettings` | See below |
| `league_id` | `str \| None` | Set when the game is part of a league (after the MVP); the core only passes it through |

**Round**

| Field | Type | Notes |
|---|---|---|
| `round_id` | `str` | |
| `title` | `str` | For example "Music" or "Mixed bag" |
| `category` | `str` | A category slug, for example `sports`, `culture`, `music`, `film` or `mixed`. Django owns the list of categories; the core treats it as a label |
| `questions` | `tuple[Question, ...]` | At least one |

**Question**

| Field | Type | Notes |
|---|---|---|
| `question_id` | `str` | |
| `kind` | `"multiple_choice" \| "true_false"` | True or false is multiple choice with two options. Later kinds (typed answers, pictures) add their own answer checking |
| `prompt` | `str` | The question text, read out as is by screen readers |
| `options` | `tuple[Option, ...]` | 2 to 4 options, in display order. Each has an `option_id` and `text`; the client labels them A to D |
| `correct_option_id` | `str` | Never sent to players while the question is open |
| `source` | `"curated" \| "host" \| "ai"` | Where the question came from; shown in results and used for reporting |
| `seconds` | `int \| None` | Overrides the game's default time for this question |

**GameSettings**

| Field | Type | MVP value | Notes |
|---|---|---|---|
| `pacing` | `"timed" \| "host" \| "mixed"` | `timed` | See [Pacing](#pacing) |
| `seconds_per_question` | `int` | host's choice, 10 to 120 | |
| `round_intro_seconds` | `int` | 5 | How long the round title shows |
| `reveal_seconds` | `int` | 8 | How long the correct answer shows |
| `leaderboard_seconds` | `int` | 8 | How long the leaderboard then shows at the end of a round; after the last round the final results come straight away |
| `max_players` | `int` | from the host's plan (10 on the free tier) | The entitlement check (BP-031, BP-080) |

## Players

| Field | Type | Notes |
|---|---|---|
| `player_id` | `str` | Opaque ID chosen by the game API, carried in the signed player token |
| `nickname` | `str` | 1 to 20 characters after trimming, unique in the game ignoring case, at least one character that can be seen, no control or hidden characters (a right-to-left override would scramble the leaderboard) |
| `time_allowance` | `0 \| 50 \| 100 \| 200` | Extra time as a percentage of each question's time. Private: never shown to other players or on the big screen |
| `member_id` | `str \| None` | The player's account, when they have one (after the MVP, for leagues). `None` for nickname-only players |

Players can join at any point until the game finishes, up to `max_players`. A late joiner scores nothing for questions that closed before they joined, and can answer the current question in the time left to them.

## States

A game is always in exactly one phase:

| Phase | Meaning |
|---|---|
| `lobby` | Players are joining; nothing has been asked yet |
| `round_intro` | The round's title and category are showing |
| `question_open` | A question is showing and answers are accepted |
| `question_closed` | Answers are closed; the correct answer, the answer counts and the leaderboard are showing |
| `finished` | The last question has been revealed; the final leaderboard is showing |
| `cancelled` | The host ended the game early |

```mermaid
stateDiagram-v2
    [*] --> lobby: game.created
    lobby --> round_intro: StartGame
    round_intro --> question_open: intro time ends, or host advances
    question_open --> question_closed: everyone answered (plus 3s) or ran out of time, or host closes
    question_closed --> question_open: next question in the round
    question_closed --> round_intro: next round
    question_closed --> finished: last question of the last round
    lobby --> cancelled: EndGame
    round_intro --> cancelled: EndGame
    question_open --> cancelled: EndGame
    question_closed --> cancelled: EndGame
    finished --> [*]
    cancelled --> [*]
```

Alongside the phase, the state holds the players, the current round and question, when the question opened, the current answers, each player's score, the results of every closed question, and a `version` that goes up by one with every change.

## Pacing

The host picks how the game moves on. The rules are the same; only what ends each phase changes.

| Phase ends when... | `timed` (MVP) | `host` (live host) | `mixed` |
|---|---|---|---|
| `round_intro` | `round_intro_seconds` pass | the host advances | the host advances |
| `question_open` | everyone has answered or run out of time, and 3 seconds have passed since the latest answer | the host closes it | as `timed` |
| `question_closed` | `reveal_seconds` pass, then `leaderboard_seconds` if a round has just ended and another follows | the host advances | the host advances |

In `host` pacing nothing happens on its own: `next_deadline` returns `None` and no answer deadlines apply, so time allowances don't matter. `mixed` keeps the questions timed but lets the host talk between them, which suits a quizmaster at a pub.

## Timing and extra time

In `timed` and `mixed` games each player has their own deadline for the open question:

```
deadline(player) = opened_at + seconds × (1 + time_allowance / 100)
```

where `seconds` is the question's own `seconds` or the game's `seconds_per_question`. A player's answer counts only if it arrives by their deadline. An answer exactly on the deadline counts. The question waits for each player who hasn't answered until their own deadline, and for 3 seconds after the latest answer; it closes when neither is left to wait for, and never later than the last player's deadline. It doesn't wait for the rest of a player's time once they have answered.

Those 3 seconds let the last player to answer correct a mistaken tap ([ADR 0011](adr/0011-three-seconds-to-change-an-answer.md)). Changing an answer starts them again; sending the same answer again doesn't, and changes nothing. Someone who has answered can change their answer until their own deadline or the closing time, whichever is sooner; someone who hasn't always has their full time. If someone joins before the question closes, it waits for them too, up to their deadline.

Speed doesn't score, so extra time is fair: it changes how long a player can think, not what they can earn. While the base time has run out but someone with extra time is still answering, the big screen shows "Waiting for 1 more player" without naming them.

## Inputs

| Input | Fields | Accepted in | What it does |
|---|---|---|---|
| `JoinGame` | `player_id`, `nickname`, `time_allowance`, `member_id`, `at` | any phase but `finished` and `cancelled` | Adds the player |
| `StartGame` | `at` | `lobby`, with at least one player | Opens the first round |
| `SubmitAnswer` | `player_id`, `question_id`, `option_id`, `at` | `question_open`, by the player's deadline | Records the answer. A player may change their answer until their deadline; the last one counts. This forgives a mistaken tap, which matters most for screen reader users |
| `Tick` | `at` | any phase | Moves the game on by one phase if its deadline has been reached; otherwise changes nothing. The next phase is timed from the tick, so if the runner stalls players still get their full time |
| `Advance` | `at` | `round_intro`, `question_open`, `question_closed`, when the pacing gives the host that step | Moves the game on, as the host |
| `EndGame` | `at` | any phase but `finished` and `cancelled` | Cancels the game |

Later inputs, not in the MVP: `RemovePlayer` (the host removes a player), `ChangeAllowance` (a player changes their extra time mid-game).

### Refusals

A refused input leaves the state unchanged and gives one reason, which the game API turns into an HTTP error:

| Reason | When |
|---|---|
| `game_over` | The game is finished or cancelled |
| `game_full` | `max_players` reached |
| `nickname_taken` | Another player has that nickname, ignoring case |
| `nickname_invalid` | Empty or blank, too long, or with control or hidden characters |
| `already_joined` | The `player_id` is already in the game |
| `unknown_player` | The `player_id` hasn't joined |
| `no_players` | `StartGame` with nobody in the lobby |
| `wrong_phase` | The input doesn't apply in the current phase |
| `wrong_question` | The answer is for a question that isn't open |
| `unknown_option` | The option isn't one of the question's options |
| `too_late` | The answer arrived after the player's deadline, or after the question was due to close |
| `not_allowed` | `Advance` in a step the pacing runs on timers |

## Scoring and the leaderboard

- One point for each correct answer. Speed doesn't matter. (Speed bonuses, BP-156, come after the MVP.)
- A question is scored once, when it closes; its result never changes after that.
- The leaderboard lists every player. Players with the same score share a rank and the next rank is skipped (1, 1, 3), and players with the same rank are listed by nickname, ignoring case.

## Events

Each accepted input returns zero or more events. Every event carries `game_id`, `seq` (the state's `version` after the input, so events are ordered within a game) and `at`. `f"{game_id}:{seq}:{type}"` is unique, which consumers use to ignore repeat deliveries.

| Event | Payload | Published to |
|---|---|---|
| `game.created` | the snapshot, answers included, so never for players (published by `GameService.create()`, with `seq` 0) | our own services |
| `player.joined` | `player_id`, `nickname` | big screen |
| `game.started` | `player_count` | |
| `round.started` | `round_index`, `round_count`, `title`, `category` | |
| `question.opened` | `round_index`, `question_index`, `question_id`, `prompt`, `options`, `closes_at` (the base deadline, without extra time) | |
| `answer.submitted` | `player_id`, `question_id` (not the option, so nobody can tell who chose what) | analytics, later metering |
| `question.closed` | `question_id`, `correct_option_id`, the count for each option, each player's result (`player_id`, `option_id`, `correct`), the leaderboard | |
| `game.finished` | the final leaderboard, and each player's `player_id`, `nickname`, `member_id`, score and rank, plus `league_id` | Django saves results (BP-037); later the league table |
| `game.cancelled` | `reason` | Django |

No event carries a player's time allowance. Events carry nicknames and opaque IDs only, never personal data.

## Views

Polling endpoints today and WebSockets later both send views built by the core from the state, so the rules about what each screen may see live in one place:

- **`big_screen_view(state)`**: the phase, the round title and category, the question and options with their letters, the base countdown, how many players have answered, and after closing the correct answer, the counts and the leaderboard. At the end of a round, `leaderboard_at` says when to switch from the answer to the leaderboard ([ADR 0016](adr/0016-big-screen-polls-for-html.md)).
- **`player_view(state, player_id)`**: the same question, the player's own deadline (including their extra time), the option they chose, and after closing whether they were right, the correct answer, their score and rank.

Neither view includes `correct_option_id` while the question is open. Both include `version`, so a client can tell when something has changed, and announce it once, rather than on every poll.

## Accessibility

The aim is that a blind or partially sighted player can join and play a whole game on their own phone with a screen reader. Most of that is front-end work (Epic 11), but the core makes it possible:

- **Time to listen.** Per-player extra time, private to the player, and `host` pacing with no timers at all.
- **Mistakes can be undone.** Answers can be changed until the deadline.
- **Everything is text.** Prompts and options are plain text, with stable letters, so they can be read out in order; later picture questions must carry alt text.
- **Announce once.** `version` in each view lets the client put each change (new question, time nearly up, answer closed, your result) into an ARIA live region exactly once.
- **Your own result first.** `player_view` gives the player's own result and rank directly, so a screen reader doesn't have to read a whole leaderboard to find them.

## Leagues (after the MVP)

The core doesn't know about leagues. A league game is an ordinary game with a `league_id` in its snapshot and players who join with a `member_id`. Django consumes `game.finished` and turns each member's rank and score into league points under the league's rules (Epic 12). Nickname-only players can still play a league game; they just don't earn league points.

## Rules that must always hold

Each rule has a Hypothesis property test with the same number, in `packages/game_core/tests/test_properties.py`:

1. A player's score never goes down.
2. An answer received after its player's deadline, or after the question closed, never scores.
3. A closed question's results never change.
4. The leaderboard always holds every player who has joined, exactly once.
5. A player's score is never more than the number of questions closed since they joined.
6. A finished or cancelled game refuses every input except `Tick`, which changes nothing.
7. `version` goes up by exactly one whenever the state changes, and never otherwise (a refusal, or a `Tick` that changes nothing).
8. A `Tick` before `next_deadline` changes nothing.
9. Extra time never shortens anyone's time: until everyone has answered, every player can answer until at least the base deadline, and a player who hasn't answered always has their full time.
10. Neither view reveals the correct answer while a question is open.
11. The same inputs from the same snapshot always produce the same states and events.

## Module layout

```
packages/game_core/src/game_core/
├── snapshot.py   # GameSnapshot, Round, Question, Option, GameSettings
├── state.py      # GameState, Player, Phase, QuestionResult
├── nicknames.py  # what makes a nickname valid, and when two are the same
├── inputs.py     # JoinGame, StartGame, SubmitAnswer, Tick, Advance, EndGame
├── events.py     # the events above
├── timing.py     # deadlines, extra time, next_deadline()
├── rules.py      # apply(), refusals
├── service.py    # GameService: plays a stored game through the ports
├── scoring.py    # answer checking, scores, leaderboard
├── views.py      # big_screen_view(), player_view()
├── ports/        # what the game needs from outside, as Protocols
└── memory/       # in-memory versions of every port, for tests
```

## Playing a stored game

`GameService` joins the rules to the ports ([ADR 0012](adr/0012-ports-and-the-game-service.md)). The game API, the game runner and later the Lambda handlers all use it, so every input is handled the same way:

1. Load the game from the **game state store**.
2. Apply the input. A refusal ends here, and changes nothing.
3. Save the new state, but only if the stored version is still the one that was loaded. If it isn't, go back to 1.
4. Tell the **game runner** when to wake the game next (`next_deadline()`).
5. Publish the events on the **event bus**, and tell the **broadcaster** that the game changed.

The contract tests in `packages/game_core/tests/adapter_contracts.py` say what every store and event bus must do. Each new adapter subclasses them.

## Decisions for later

- **Disconnected players.** With polling, the core can't tell who has left, so a question waits for their deadline. `RemovePlayer`, or a heartbeat from the WebSocket server, can fix this later.
- **Changing extra time mid-game.** Left out of the MVP; the allowance is set on the join screen.
- **Team play** (BP-122) adds a team between players and answers; the scoring and leaderboard rules apply to teams instead.
