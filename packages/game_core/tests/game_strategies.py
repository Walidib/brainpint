"""A sample game, and Hypothesis strategies for random ones.

A game is drawn one input at a time, looking at the state so far. That
lets it aim at the moments where mistakes hide, such as a millisecond
either side of a deadline, instead of hoping to hit them by chance.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from game_driver import START
from hypothesis import strategies as st

from game_core.inputs import (
    Advance,
    EndGame,
    GameInput,
    JoinGame,
    StartGame,
    SubmitAnswer,
    Tick,
)
from game_core.rules import Accepted, Outcome, Rejected, apply
from game_core.snapshot import (
    GameSettings,
    GameSnapshot,
    Option,
    Pacing,
    Question,
    Round,
)
from game_core.state import GameState, Phase, TimeAllowance
from game_core.timing import answer_deadline, next_deadline

# One more player than any game has room for, so some are turned away.
_PLAYER_IDS = ["p1", "p2", "p3", "p4"]
_MAX_PLAYERS = len(_PLAYER_IDS) - 1
_ALLOWANCES: list[TimeAllowance] = [0, 50, 100, 200]
_LENGTHS = [10, 30, 60, 90]
_INPUTS_AFTER_THE_END = 3

# The inputs to choose from in each phase. Repeating one makes it
# likelier, so most games get somewhere; every phase still gets inputs
# that don't belong in it.
_LIKELY: dict[Phase, list[type[GameInput]]] = {
    Phase.LOBBY: [
        JoinGame,
        StartGame,
        StartGame,
        JoinGame,
        StartGame,
        Tick,
        SubmitAnswer,
        Advance,
    ],
    Phase.ROUND_INTRO: [Tick, Advance, Tick, Advance, JoinGame, SubmitAnswer, StartGame],
    Phase.QUESTION_OPEN: [SubmitAnswer, SubmitAnswer, SubmitAnswer, Tick, Advance, JoinGame],
    Phase.QUESTION_CLOSED: [Tick, Advance, Tick, Advance, JoinGame, SubmitAnswer],
    Phase.FINISHED: [Tick, JoinGame, StartGame, SubmitAnswer, Advance, EndGame],
    Phase.CANCELLED: [Tick, JoinGame, StartGame, SubmitAnswer, Advance, EndGame],
}


def _sample_question(question_id: str) -> Question:
    """Build a question whose right answer is always option "a".

    Args:
        question_id (str): Its ID.

    Returns:
        Question: A question with the options "a", "b" and "c".
    """
    return Question(
        question_id=question_id,
        prompt=f"What is the answer to {question_id}?",
        options=tuple(Option(option_id=letter, text=letter.upper()) for letter in "abc"),
        correct_option_id="a",
    )


def playable_snapshot() -> GameSnapshot:
    """Build a small game: two questions, then a round of one.

    Returns:
        GameSnapshot: A timed game with 20 seconds per question.
    """
    return GameSnapshot(
        game_id="game-1",
        code="ABCD",
        rounds=(
            Round(
                round_id="r1",
                title="Music",
                category="music",
                questions=(_sample_question("q1"), _sample_question("q2")),
            ),
            Round(
                round_id="r2", title="Film", category="film", questions=(_sample_question("q3"),)
            ),
        ),
        settings=GameSettings(seconds_per_question=20, max_players=4),
    )


@dataclass(frozen=True)
class Step:
    """One input to a game, and what came of it.

    Attributes:
        before (GameState): The game before the input.
        game_input (GameInput): The input.
        outcome (Outcome): What `apply()` returned.
    """

    before: GameState
    game_input: GameInput
    outcome: Outcome

    @property
    def after(self) -> GameState:
        """Find the game after the input.

        Returns:
            GameState: The new state, or the same one after a refusal.
        """
        return self.outcome.state if isinstance(self.outcome, Accepted) else self.before


@dataclass(frozen=True, repr=False)
class History:
    """A random game, from the lobby to wherever it got to.

    Attributes:
        start (GameState): The empty lobby.
        steps (tuple[Step, ...]): Every input, in order.
    """

    start: GameState
    steps: tuple[Step, ...]

    @property
    def states(self) -> list[GameState]:
        """List every state the game was in.

        Returns:
            list[GameState]: The lobby, then the state after each step.
        """
        return [self.start, *(step.after for step in self.steps)]

    def __repr__(self) -> str:
        """Describe the game briefly, for Hypothesis to print.

        Returns:
            str: The quiz, then each input with the phase it led to or
                the reason it was refused.
        """
        lines = [repr(self.start.snapshot)]
        for step in self.steps:
            refusal = step.outcome.reason if isinstance(step.outcome, Rejected) else None
            lines.append(f"{step.game_input} -> {refusal or step.after.phase}")
        return "\n".join(lines)


@st.composite
def snapshots(draw: st.DrawFn) -> GameSnapshot:
    """Draw a quiz of one or two rounds, short enough to be finished.

    Args:
        draw (st.DrawFn): Draws a value from another strategy.

    Returns:
        GameSnapshot: A playable game, in any pacing.
    """
    sizes = draw(st.lists(st.integers(1, 2), min_size=1, max_size=2))
    return GameSnapshot(
        game_id="game",
        code="ABCD",
        rounds=tuple(
            Round(
                round_id=f"r{number}",
                title=f"Round {number}",
                category="mixed",
                questions=tuple(draw(_questions(f"r{number}q{place}")) for place in range(size)),
            )
            for number, size in enumerate(sizes)
        ),
        settings=GameSettings(
            seconds_per_question=draw(st.integers(10, 120)),
            max_players=draw(st.integers(1, _MAX_PLAYERS)),
            pacing=draw(st.sampled_from(Pacing)),
        ),
    )


@st.composite
def _questions(draw: st.DrawFn, question_id: str) -> Question:
    """Draw a question with two to four options.

    Args:
        draw (st.DrawFn): Draws a value from another strategy.
        question_id (str): The question's ID.

    Returns:
        Question: The question, some with their own time.
    """
    letters = "abcd"[: draw(st.integers(2, 4))]
    return Question(
        question_id=question_id,
        prompt=f"Question {question_id}",
        options=tuple(Option(option_id=letter, text=letter) for letter in letters),
        correct_option_id=draw(st.sampled_from(letters)),
        seconds=draw(st.none() | st.integers(10, 120)),
    )


@st.composite
def histories(draw: st.DrawFn) -> History:
    """Draw a whole game: a quiz, then inputs, both sensible and not.

    Args:
        draw (st.DrawFn): Draws a value from another strategy.

    Returns:
        History: The game, with every step it took.
    """
    start = state = GameState(snapshot=draw(snapshots()))
    # Few games are cancelled, or hardly any would reach the end.
    may_cancel = draw(st.integers(0, 4)) == 4
    now, steps, after_the_end = START, [], 0
    for _ in range(draw(st.sampled_from(_LENGTHS))):
        if state.phase.is_over:
            after_the_end += 1
            if after_the_end > _INPUTS_AFTER_THE_END:
                break
        # Once someone has joined, most games should get going.
        ready = state.phase is Phase.LOBBY and len(state.players) > 0
        kinds = _LIKELY[state.phase] + [StartGame] * 6 * ready + [EndGame] * may_cancel
        kind = draw(st.sampled_from(kinds))
        now = draw(_times(kind, state, now))
        game_input = draw(_inputs(kind, state, now))
        step = Step(before=state, game_input=game_input, outcome=apply(state, game_input))
        steps.append(step)
        state = step.after
    return History(start=start, steps=tuple(steps))


def _times(kind: type[GameInput], state: GameState, now: datetime) -> st.SearchStrategy[datetime]:
    """Choose when the next input happens.

    Args:
        kind (type[GameInput]): The kind of input. Most ticks
            come near a deadline, as a runner's would, but few answers
            do, or the time would be gone before most were given.
        state (GameState): The game.
        now (datetime): When the last one happened.

    Returns:
        st.SearchStrategy[datetime]: A little later, or within a
            millisecond of any deadline still to come.
    """
    due = [next_deadline(state), *(answer_deadline(state, player) for player in state.players)]
    edges = {
        deadline + timedelta(milliseconds=offset)
        for deadline in due
        if deadline is not None
        for offset in (-1, 0, 1)
    }
    later = st.integers(0, 10).map(lambda seconds: now + timedelta(seconds=seconds))
    ahead = sorted(edge for edge in edges if edge >= now)
    if not ahead:
        return later
    in_ten = 7 if kind is Tick else 2
    return st.integers(0, 9).flatmap(
        lambda dice: st.sampled_from(ahead) if dice < in_ten else later
    )


def _inputs(kind: type[GameInput], state: GameState, at: datetime) -> st.SearchStrategy[GameInput]:
    """Choose an input of one kind.

    Args:
        kind (type[GameInput]): The kind.
        state (GameState): The game.
        at (datetime): When it happens.

    Returns:
        st.SearchStrategy[GameInput]: Mostly valid inputs, with some
            unknown players, questions and options.
    """
    if kind is JoinGame:
        return st.builds(
            JoinGame,
            at=st.just(at),
            player_id=st.sampled_from(_PLAYER_IDS),
            nickname=st.sampled_from(["Sam", "sam", "Ali", "Zoë", "Bea", ""]),
            time_allowance=st.sampled_from(_ALLOWANCES),
        )
    if kind is SubmitAnswer:
        current = state.current_question
        joined = [player.player_id for player in state.players]
        option_ids = [option.option_id for option in current.options]
        return st.builds(
            SubmitAnswer,
            at=st.just(at),
            player_id=st.sampled_from(joined * 4 + _PLAYER_IDS),
            # Once in a while, a question that was never asked.
            question_id=st.sampled_from([current.question_id] * 9 + ["other"]),
            option_id=st.sampled_from([*option_ids, *[current.correct_option_id] * 3, "z"]),
        )
    return st.builds(kind, at=st.just(at))
