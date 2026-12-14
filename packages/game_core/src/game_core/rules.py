"""The rules of the game: one state and one input give the next state.

`apply()` is the only way to change a game. It is a pure function, so
the same inputs always play out the same way.
"""

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from game_core.events import (
    AnswerSubmitted,
    FinalStanding,
    GameCancelled,
    GameEvent,
    GameFinished,
    GameStarted,
    PlayerJoined,
    QuestionClosed,
    QuestionOpened,
    RoundStarted,
)
from game_core.inputs import Advance, GameInput, JoinGame, StartGame, SubmitAnswer, Tick
from game_core.nicknames import clean_nickname, nickname_key
from game_core.scoring import leaderboard, mark, option_counts
from game_core.snapshot import Pacing
from game_core.state import Answer, GameState, Phase, Player
from game_core.timing import answer_deadline, base_deadline, next_deadline

# The phases the host ends, for each pacing.
_HOST_ENDS = {
    Pacing.TIMED: frozenset[Phase](),
    Pacing.MIXED: frozenset({Phase.ROUND_INTRO, Phase.QUESTION_CLOSED}),
    Pacing.HOST: frozenset({Phase.ROUND_INTRO, Phase.QUESTION_OPEN, Phase.QUESTION_CLOSED}),
}


class Refusal(StrEnum):
    """Why an input was refused. The game API turns each into an error.

    Attributes:
        GAME_OVER (str): The game is finished or cancelled.
        GAME_FULL (str): No more players may join.
        NICKNAME_TAKEN (str): Another player has that nickname.
        NICKNAME_INVALID (str): The nickname is empty, too long or has
            hidden characters.
        ALREADY_JOINED (str): The player is already in the game.
        UNKNOWN_PLAYER (str): The player hasn't joined.
        NO_PLAYERS (str): There is nobody to start the game with.
        WRONG_PHASE (str): The input doesn't apply at the moment.
        WRONG_QUESTION (str): The answer is for another question.
        UNKNOWN_OPTION (str): The question has no such option.
        TOO_LATE (str): The answer came after the player's deadline.
        NOT_ALLOWED (str): A timer ends this phase, not the host.
    """

    GAME_OVER = "game_over"
    GAME_FULL = "game_full"
    NICKNAME_TAKEN = "nickname_taken"
    NICKNAME_INVALID = "nickname_invalid"
    ALREADY_JOINED = "already_joined"
    UNKNOWN_PLAYER = "unknown_player"
    NO_PLAYERS = "no_players"
    WRONG_PHASE = "wrong_phase"
    WRONG_QUESTION = "wrong_question"
    UNKNOWN_OPTION = "unknown_option"
    TOO_LATE = "too_late"
    NOT_ALLOWED = "not_allowed"


@dataclass(frozen=True, slots=True)
class Accepted:
    """The input was accepted.

    Attributes:
        state (GameState): The game now; the same object as before if
            nothing changed.
        events (tuple[GameEvent, ...]): What happened, in order.
    """

    state: GameState
    events: tuple[GameEvent, ...] = ()


@dataclass(frozen=True, slots=True)
class Rejected:
    """The input was refused, and the game is as it was.

    Attributes:
        reason (Refusal): Why.
    """

    reason: Refusal


type Outcome = Accepted | Rejected


def apply(state: GameState, game_input: GameInput) -> Outcome:
    """Apply one input to a game.

    Args:
        state (GameState): The game now.
        game_input (GameInput): What was asked of it, and when.

    Returns:
        Outcome: The next state with the events that led to it, or the
            reason the input was refused.
    """
    if isinstance(game_input, Tick):
        return _tick(state, game_input)
    if state.phase.is_over:
        return Rejected(Refusal.GAME_OVER)
    if isinstance(game_input, JoinGame):
        return _join(state, game_input)
    if isinstance(game_input, StartGame):
        return _start(state, game_input)
    if isinstance(game_input, SubmitAnswer):
        return _answer(state, game_input)
    if isinstance(game_input, Advance):
        return _advance(state, game_input)
    return _cancel(state, game_input.at)


# One function for each input.


def _join(state: GameState, join: JoinGame) -> Outcome:
    """Add a player, at any point until the game is over.

    Args:
        state (GameState): The game.
        join (JoinGame): Who wants to play.

    Returns:
        Outcome: The game with the player in it, or a refusal.
    """
    if state.player(join.player_id):
        return Rejected(Refusal.ALREADY_JOINED)
    nickname = clean_nickname(join.nickname)
    if nickname is None:
        return Rejected(Refusal.NICKNAME_INVALID)
    if len(state.players) >= state.snapshot.settings.max_players:
        return Rejected(Refusal.GAME_FULL)
    if nickname_key(nickname) in {nickname_key(player.nickname) for player in state.players}:
        return Rejected(Refusal.NICKNAME_TAKEN)
    player = Player(
        player_id=join.player_id,
        nickname=nickname,
        time_allowance=join.time_allowance,
        member_id=join.member_id,
    )
    state = replace(_next_version(state), players=(*state.players, player))
    joined = PlayerJoined(
        game_id=state.snapshot.game_id,
        seq=state.version,
        at=join.at,
        player_id=player.player_id,
        nickname=nickname,
    )
    return Accepted(state, (joined,))


def _start(state: GameState, start: StartGame) -> Outcome:
    """Leave the lobby and introduce the first round.

    Args:
        state (GameState): The game.
        start (StartGame): When the host started it.

    Returns:
        Outcome: The game in its first round's intro, or a refusal.
    """
    if state.phase is not Phase.LOBBY:
        return Rejected(Refusal.WRONG_PHASE)
    if not state.players:
        return Rejected(Refusal.NO_PLAYERS)
    state = _next_version(state)
    started = GameStarted(
        game_id=state.snapshot.game_id,
        seq=state.version,
        at=start.at,
        player_count=len(state.players),
    )
    introduced = _introduce_round(state, 0, start.at)
    return Accepted(introduced.state, (started, *introduced.events))


def _answer(state: GameState, submit: SubmitAnswer) -> Outcome:
    """Record a player's answer, replacing any earlier one.

    Args:
        state (GameState): The game.
        submit (SubmitAnswer): The answer.

    Returns:
        Outcome: The game with the answer in it, or a refusal. Sending
            the same answer again is accepted and changes nothing, so a
            phone may safely retry.
    """
    player = state.player(submit.player_id)
    if player is None:
        return Rejected(Refusal.UNKNOWN_PLAYER)
    if state.phase is not Phase.QUESTION_OPEN:
        return Rejected(Refusal.WRONG_PHASE)
    question = state.current_question
    if submit.question_id != question.question_id:
        return Rejected(Refusal.WRONG_QUESTION)
    if submit.option_id not in {option.option_id for option in question.options}:
        return Rejected(Refusal.UNKNOWN_OPTION)
    deadline = answer_deadline(state, player)
    if deadline is not None and submit.at > deadline:
        return Rejected(Refusal.TOO_LATE)
    earlier = state.answer_from(player.player_id)
    if earlier and earlier.option_id == submit.option_id:
        return Accepted(state)
    others = tuple(answer for answer in state.answers if answer is not earlier)
    answer = Answer(player_id=player.player_id, option_id=submit.option_id, at=submit.at)
    state = replace(_next_version(state), answers=(*others, answer))
    submitted = AnswerSubmitted(
        game_id=state.snapshot.game_id,
        seq=state.version,
        at=submit.at,
        player_id=player.player_id,
        question_id=question.question_id,
    )
    return Accepted(state, (submitted,))


def _tick(state: GameState, tick: Tick) -> Accepted:
    """Move the game on if its current phase has run out of time.

    One tick moves it one phase at most, and the next phase is timed
    from the tick. If the runner stalls, players still get their full
    time on the next question.

    Args:
        state (GameState): The game.
        tick (Tick): The time now.

    Returns:
        Accepted: The game, moved on or exactly as it was.
    """
    deadline = next_deadline(state)
    if deadline is None or tick.at < deadline:
        return Accepted(state)
    return _move_on(_next_version(state), tick.at)


def _advance(state: GameState, advance: Advance) -> Outcome:
    """Move the game on for the host.

    Args:
        state (GameState): The game.
        advance (Advance): When the host asked.

    Returns:
        Outcome: The game in its next phase, or a refusal.
    """
    if state.phase is Phase.LOBBY:
        return Rejected(Refusal.WRONG_PHASE)
    if state.phase not in _HOST_ENDS[state.snapshot.settings.pacing]:
        return Rejected(Refusal.NOT_ALLOWED)
    return _move_on(_next_version(state), advance.at)


def _cancel(state: GameState, at: datetime) -> Accepted:
    """End the game early.

    Args:
        state (GameState): The game.
        at (datetime): When the host ended it.

    Returns:
        Accepted: The cancelled game.
    """
    state = replace(_next_version(state), phase=Phase.CANCELLED, phase_started_at=None)
    cancelled = GameCancelled(
        game_id=state.snapshot.game_id, seq=state.version, at=at, reason="host_ended"
    )
    return Accepted(state, (cancelled,))


# The steps of a game. Each is given a state whose version has already
# gone up, so one input raises it once however many steps it takes.


def _next_version(state: GameState) -> GameState:
    """Raise the version, ready for a change.

    Args:
        state (GameState): The game.

    Returns:
        GameState: The same game, one version later.
    """
    return replace(state, version=state.version + 1)


def _move_on(state: GameState, at: datetime) -> Accepted:
    """Go from the current phase to the one that follows it.

    Args:
        state (GameState): A game that has started and isn't over.
        at (datetime): When the new phase begins.

    Returns:
        Accepted: The game in its next phase.
    """
    if state.phase is Phase.ROUND_INTRO:
        return _open_question(state, 0, at)
    if state.phase is Phase.QUESTION_OPEN:
        return _close_question(state, at)
    if state.question_index + 1 < len(state.current_round.questions):
        return _open_question(state, state.question_index + 1, at)
    if state.round_index + 1 < len(state.snapshot.rounds):
        return _introduce_round(state, state.round_index + 1, at)
    return _finish(state, at)


def _introduce_round(state: GameState, round_index: int, at: datetime) -> Accepted:
    """Show a round's title.

    Args:
        state (GameState): The game.
        round_index (int): Which round, from 0.
        at (datetime): When it begins.

    Returns:
        Accepted: The game in the round's intro.
    """
    state = replace(
        state,
        phase=Phase.ROUND_INTRO,
        round_index=round_index,
        question_index=0,
        phase_started_at=at,
    )
    started = RoundStarted(
        game_id=state.snapshot.game_id,
        seq=state.version,
        at=at,
        round_index=round_index,
        round_count=len(state.snapshot.rounds),
        title=state.current_round.title,
        category=state.current_round.category,
    )
    return Accepted(state, (started,))


def _open_question(state: GameState, question_index: int, at: datetime) -> Accepted:
    """Show a question and start taking answers.

    Args:
        state (GameState): The game.
        question_index (int): Which question in the round, from 0.
        at (datetime): When it opens.

    Returns:
        Accepted: The game with the question open.
    """
    state = replace(
        state, phase=Phase.QUESTION_OPEN, question_index=question_index, phase_started_at=at
    )
    question = state.current_question
    opened = QuestionOpened(
        game_id=state.snapshot.game_id,
        seq=state.version,
        at=at,
        round_index=state.round_index,
        question_index=question_index,
        question_id=question.question_id,
        prompt=question.prompt,
        options=question.options,
        closes_at=base_deadline(state),
    )
    return Accepted(state, (opened,))


def _close_question(state: GameState, at: datetime) -> Accepted:
    """Stop taking answers, mark them, and show the right one.

    Args:
        state (GameState): The game, with a question open.
        at (datetime): When it closes.

    Returns:
        Accepted: The game with the question marked.
    """
    question, result = state.current_question, mark(state)
    state = replace(
        state,
        phase=Phase.QUESTION_CLOSED,
        phase_started_at=at,
        answers=(),
        results=(*state.results, result),
    )
    closed = QuestionClosed(
        game_id=state.snapshot.game_id,
        seq=state.version,
        at=at,
        question_id=question.question_id,
        correct_option_id=question.correct_option_id,
        option_counts=option_counts(question, result),
        player_results=result.player_results,
        leaderboard=leaderboard(state),
    )
    return Accepted(state, (closed,))


def _finish(state: GameState, at: datetime) -> Accepted:
    """End the game after its last question.

    Args:
        state (GameState): The game, with its last question closed.
        at (datetime): When it ends.

    Returns:
        Accepted: The finished game.
    """
    state = replace(state, phase=Phase.FINISHED, phase_started_at=None)
    members = {player.player_id: player.member_id for player in state.players}
    finished = GameFinished(
        game_id=state.snapshot.game_id,
        seq=state.version,
        at=at,
        standings=tuple(
            FinalStanding(
                player_id=row.player_id,
                nickname=row.nickname,
                member_id=members[row.player_id],
                score=row.score,
                rank=row.rank,
            )
            for row in leaderboard(state)
        ),
        league_id=state.snapshot.league_id,
    )
    return Accepted(state, (finished,))
