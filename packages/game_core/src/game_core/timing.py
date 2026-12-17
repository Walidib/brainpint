"""When things happen: deadlines, extra time, and what is timed.

Nothing here reads a clock. The functions say when something is due;
the runner waits until then.
"""

from datetime import datetime, timedelta

from game_core.snapshot import Pacing
from game_core.state import GameState, Phase, Player, TimeAllowance

# How long a question stays open after the latest answer, so that the
# last player can still correct a mistaken tap (ADR 0011).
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
            the question's closing time if that is sooner, which it
            can only be once they have answered; None if nothing is
            timed.
    """
    own, closes = _deadline(state, player.time_allowance), next_deadline(state)
    return min(own, closes) if own and closes else None


def leaderboard_at(state: GameState) -> datetime | None:
    """Say when the right answer gives way to the leaderboard.

    That happens once a round, after its last question. It isn't a
    phase of its own, as nothing about the game changes: the screens
    simply show something else.

    Args:
        state (GameState): The game.

    Returns:
        datetime | None: The time; None unless a round's last question
            has closed, or if it was the last round, as the final
            results come next.
    """
    if state.phase is not Phase.QUESTION_CLOSED or state.phase_started_at is None:
        return None
    if state.question_index + 1 < len(state.current_round.questions):
        return None
    if state.round_index + 1 == len(state.snapshot.rounds):
        return None
    return state.phase_started_at + timedelta(seconds=state.snapshot.settings.reveal_seconds)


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
    if state.phase is Phase.ROUND_INTRO:
        return state.phase_started_at + timedelta(seconds=settings.round_intro_seconds)
    if (leaderboard := leaderboard_at(state)) is not None:
        return leaderboard + timedelta(seconds=settings.leaderboard_seconds)
    return state.phase_started_at + timedelta(seconds=settings.reveal_seconds)


def _question_closes(state: GameState) -> datetime | None:
    """Work out when the open question closes.

    It waits for each player who hasn't answered until their own time
    runs out, and for 3 seconds after the latest answer. It doesn't
    wait for the rest of an answered player's time.

    Args:
        state (GameState): The game, with a question open.

    Returns:
        datetime | None: The closing time, never later than the last
            player's deadline; None if the host closes it.
    """
    deadlines = {
        player.player_id: deadline
        for player in state.players
        if (deadline := _deadline(state, player.time_allowance)) is not None
    }
    if not deadlines:
        return None
    answered = {answer.player_id for answer in state.answers}
    waits = [deadline for player_id, deadline in deadlines.items() if player_id not in answered]
    if state.answers:
        latest = max(answer.at for answer in state.answers)
        waits.append(min(latest + CHANGE_OF_MIND, max(deadlines.values())))
    return max(waits)
