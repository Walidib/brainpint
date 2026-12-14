"""When things happen: deadlines, extra time, and what is timed.

Nothing here reads a clock. The functions say when something is due;
the runner waits until then.
"""

from datetime import datetime, timedelta

from game_core.snapshot import Pacing
from game_core.state import GameState, Phase, Player, TimeAllowance

# How long a question stays open once everyone has answered, so that
# the last player can still correct a mistaken tap (ADR 0011).
CHANGE_OF_MIND = timedelta(seconds=3)


def _deadline(state: GameState, time_allowance: TimeAllowance) -> datetime | None:
    """Work out when the open question's time runs out.

    Args:
        state (GameState): The game.
        time_allowance (TimeAllowance): Extra time, as a percentage.

    Returns:
        datetime | None: The deadline, or None if no question is open
            or the host runs the questions.
    """
    settings = state.snapshot.settings
    if (
        state.phase_started_at is None
        or state.phase is not Phase.QUESTION_OPEN
        or settings.pacing is Pacing.HOST
    ):
        return None
    seconds = state.current_question.seconds or settings.seconds_per_question
    return state.phase_started_at + timedelta(seconds=seconds) * (100 + time_allowance) / 100


def base_deadline(state: GameState) -> datetime | None:
    """Work out the open question's deadline without extra time.

    Args:
        state (GameState): The game.

    Returns:
        datetime | None: The deadline, or None if nothing is timed.
    """
    return _deadline(state, 0)


def answer_deadline(state: GameState, player: Player) -> datetime | None:
    """Work out until when a player may answer or change their answer.

    Args:
        state (GameState): The game.
        player (Player): The player.

    Returns:
        datetime | None: Their own deadline with their extra time, or
            the question's closing time if everyone has answered and
            that is sooner; None if nothing is timed.
    """
    own, closes = _deadline(state, player.time_allowance), next_deadline(state)
    return min(own, closes) if own and closes else None


def next_deadline(state: GameState) -> datetime | None:
    """Say when the game next moves on by itself.

    The runner sends a `Tick` then.

    Args:
        state (GameState): The game.

    Returns:
        datetime | None: The time, or None if the game is waiting for
            someone, or is over.
    """
    settings = state.snapshot.settings
    if state.phase is Phase.QUESTION_OPEN:
        return _question_closes(state)
    if state.phase_started_at is None or settings.pacing is not Pacing.TIMED:
        return None
    seconds = (
        settings.round_intro_seconds
        if state.phase is Phase.ROUND_INTRO
        else settings.reveal_seconds
    )
    return state.phase_started_at + timedelta(seconds=seconds)


def _question_closes(state: GameState) -> datetime | None:
    """Work out when the open question closes.

    Args:
        state (GameState): The game, with a question open.

    Returns:
        datetime | None: The last player's deadline; or, once everyone
            has answered, 3 seconds after the latest answer if that is
            sooner; None if the host closes it.
    """
    deadlines = [
        deadline
        for player in state.players
        if (deadline := _deadline(state, player.time_allowance)) is not None
    ]
    if not deadlines:
        return None
    last = max(deadlines)
    if len(state.answers) < len(state.players):
        return last
    return min(last, max(answer.at for answer in state.answers) + CHANGE_OF_MIND)
