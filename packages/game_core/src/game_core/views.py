"""What each screen may see.

Polling and, later, WebSockets send these views and never the state
itself, so the rules about who sees what live here alone. The right
answer is included only once a question has closed, and nobody's extra
time is ever included.
"""

from dataclasses import dataclass
from datetime import datetime

from game_core.scoring import LeaderboardRow, OptionCount, leaderboard, option_counts
from game_core.snapshot import QuestionKind
from game_core.state import GameState, Phase
from game_core.timing import answer_deadline, base_deadline, leaderboard_at, next_deadline

_LETTERS = "ABCD"


@dataclass(frozen=True, slots=True, kw_only=True)
class OptionView:
    """An option, with the letter it is known by.

    Attributes:
        letter (str): "A" to "D", in display order.
        option_id (str): The option's ID, sent back as the answer.
        text (str): What it says.
    """

    letter: str
    option_id: str
    text: str


@dataclass(frozen=True, slots=True, kw_only=True)
class QuestionView:
    """The question being asked or revealed.

    Attributes:
        question_id (str): Its ID.
        number (int): Its place in the round, from 1.
        count (int): How many questions the round has.
        kind (QuestionKind): Multiple choice, or true or false.
        prompt (str): Its text.
        options (tuple[OptionView, ...]): Its options, in order.
        correct_option_id (str | None): The right option; None while
            the question is open.
    """

    question_id: str
    number: int
    count: int
    kind: QuestionKind
    prompt: str
    options: tuple[OptionView, ...]
    correct_option_id: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class RoundView:
    """The round being played.

    Attributes:
        number (int): Its place in the game, from 1.
        count (int): How many rounds the game has.
        title (str): Its title.
        category (str): Its category.
        questions (int): How many questions it has.
        seconds (int | None): The time for each of them; None if they
            differ.
    """

    number: int
    count: int
    title: str
    category: str
    questions: int
    seconds: int | None


@dataclass(frozen=True, slots=True, kw_only=True)
class BigScreenView:
    """What everyone in the room sees.

    Attributes:
        version (int): Changes whenever the game does.
        phase (Phase): What the game is doing.
        code (str): The code to join with.
        round (RoundView | None): The round, while one is being played.
        question (QuestionView | None): The question, while it is open
            or being revealed.
        closes_at (datetime | None): When the countdown ends, without
            anyone's extra time; None if nothing is being timed.
        players (tuple[str, ...]): Nicknames, in the order they joined.
        answered_count (int): How many have answered the open question.
        option_counts (tuple[OptionCount, ...]): How many chose each
            option; empty until the question closes.
        leaderboard (tuple[LeaderboardRow, ...]): The standings; empty
            until a question closes.
        leaderboard_at (datetime | None): When to show the standings in
            place of the right answer; None unless a round has just
            ended and another follows.
    """

    version: int
    phase: Phase
    code: str
    round: RoundView | None
    question: QuestionView | None
    closes_at: datetime | None
    players: tuple[str, ...]
    answered_count: int
    option_counts: tuple[OptionCount, ...]
    leaderboard: tuple[LeaderboardRow, ...]
    leaderboard_at: datetime | None


@dataclass(frozen=True, slots=True, kw_only=True)
class PlayerView:
    """What one player sees on their own phone.

    Attributes:
        version (int): Changes whenever the game does.
        phase (Phase): What the game is doing.
        nickname (str): Their nickname.
        round (RoundView | None): The round, while one is being played.
        question (QuestionView | None): The question, while it is open
            or being revealed.
        answer_by (datetime | None): Until when they may answer, with
            their extra time; None if nothing is being timed.
        chosen_option_id (str | None): What they chose, if they have.
        correct (bool | None): Whether they were right; None until the
            question closes, or if they joined after it did.
        score (int): Their score so far.
        rank (int): Their rank so far.
    """

    version: int
    phase: Phase
    nickname: str
    round: RoundView | None
    question: QuestionView | None
    answer_by: datetime | None
    chosen_option_id: str | None
    correct: bool | None
    score: int
    rank: int


def big_screen_view(state: GameState) -> BigScreenView:
    """Show a game to the whole room.

    Args:
        state (GameState): The game.

    Returns:
        BigScreenView: What the big screen may show.
    """
    closed = state.phase is Phase.QUESTION_CLOSED
    base, closes = base_deadline(state), next_deadline(state)
    return BigScreenView(
        version=state.version,
        phase=state.phase,
        code=state.snapshot.code,
        round=_round_view(state),
        question=_question_view(state),
        closes_at=min(base, closes) if base and closes else None,
        players=tuple(player.nickname for player in state.players),
        answered_count=len(state.answers),
        option_counts=(option_counts(state.current_question, state.results[-1]) if closed else ()),
        leaderboard=leaderboard(state) if closed or state.phase is Phase.FINISHED else (),
        leaderboard_at=leaderboard_at(state),
    )


def player_view(state: GameState, player_id: str) -> PlayerView | None:
    """Show a game to one player.

    Args:
        state (GameState): The game.
        player_id (str): The player.

    Returns:
        PlayerView | None: What their phone may show, or None if they
            haven't joined.
    """
    player = state.player(player_id)
    if player is None:
        return None
    place = next(row for row in leaderboard(state) if row.player_id == player_id)
    answer = state.answer_from(player_id)
    chosen, correct = answer.option_id if answer else None, None
    if state.phase is Phase.QUESTION_CLOSED:
        for result in state.results[-1].player_results:
            if result.player_id == player_id:
                chosen, correct = result.option_id, result.correct
    return PlayerView(
        version=state.version,
        phase=state.phase,
        nickname=player.nickname,
        round=_round_view(state),
        question=_question_view(state),
        answer_by=answer_deadline(state, player),
        chosen_option_id=chosen,
        correct=correct,
        score=place.score,
        rank=place.rank,
    )


def _round_view(state: GameState) -> RoundView | None:
    """Describe the round, if one is being played.

    Args:
        state (GameState): The game.

    Returns:
        RoundView | None: The round; None in the lobby and once the
            game is over.
    """
    if state.phase is Phase.LOBBY or state.phase.is_over:
        return None
    default = state.snapshot.settings.seconds_per_question
    times = {question.seconds or default for question in state.current_round.questions}
    return RoundView(
        number=state.round_index + 1,
        count=len(state.snapshot.rounds),
        title=state.current_round.title,
        category=state.current_round.category,
        questions=len(state.current_round.questions),
        seconds=times.pop() if len(times) == 1 else None,
    )


def _question_view(state: GameState) -> QuestionView | None:
    """Describe the question, if it has been asked.

    Args:
        state (GameState): The game.

    Returns:
        QuestionView | None: The question, with the right answer only
            once it has closed; None in any other phase.
    """
    if state.phase not in (Phase.QUESTION_OPEN, Phase.QUESTION_CLOSED):
        return None
    question = state.current_question
    closed = state.phase is Phase.QUESTION_CLOSED
    return QuestionView(
        question_id=question.question_id,
        number=state.question_index + 1,
        count=len(state.current_round.questions),
        kind=question.kind,
        prompt=question.prompt,
        options=tuple(
            OptionView(letter=letter, option_id=option.option_id, text=option.text)
            for letter, option in zip(_LETTERS, question.options, strict=False)
        ),
        correct_option_id=question.correct_option_id if closed else None,
    )
