"""The state of a game at one moment.

A state is never changed. The rules build a new one each time, so an
old state stays valid, and can be compared, stored or replayed.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Literal, get_args

from game_core.snapshot import GameSnapshot, Question, Round

# Extra time, as a percentage of each question's time.
type TimeAllowance = Literal[0, 50, 100, 200]
TIME_ALLOWANCES: tuple[int, ...] = get_args(TimeAllowance.__value__)


class Phase(StrEnum):
    """What the game is doing; it is always in exactly one phase.

    Attributes:
        LOBBY (str): Players are joining.
        ROUND_INTRO (str): A round's title is showing.
        QUESTION_OPEN (str): A question is showing and can be answered.
        QUESTION_CLOSED (str): The right answer is showing.
        FINISHED (str): The final leaderboard is showing.
        CANCELLED (str): The host ended the game early.
    """

    LOBBY = "lobby"
    ROUND_INTRO = "round_intro"
    QUESTION_OPEN = "question_open"
    QUESTION_CLOSED = "question_closed"
    FINISHED = "finished"
    CANCELLED = "cancelled"

    @property
    def is_over(self) -> bool:
        """Say whether nothing more can happen in the game.

        Returns:
            bool: True once the game is finished or cancelled.
        """
        return self in (Phase.FINISHED, Phase.CANCELLED)


@dataclass(frozen=True, slots=True, kw_only=True)
class Player:
    """Someone who has joined the game.

    Attributes:
        player_id (str): An opaque ID chosen by the game API.
        nickname (str): The name other players see.
        time_allowance (TimeAllowance): Extra time, as a percentage.
            Private: no event or other player's view may include it.
        member_id (str | None): The player's account, if they have one.
    """

    player_id: str
    nickname: str
    time_allowance: TimeAllowance = 0
    member_id: str | None = None

    def __post_init__(self) -> None:
        """Check the extra time, which may come from stored data.

        Raises:
            ValueError: If it isn't one of the allowances on offer.
        """
        if self.time_allowance not in TIME_ALLOWANCES:
            raise ValueError(f"Extra time must be one of {TIME_ALLOWANCES}.")


@dataclass(frozen=True, slots=True, kw_only=True)
class Answer:
    """A player's latest answer to the open question.

    Attributes:
        player_id (str): Who answered.
        option_id (str): The option they chose.
        at (datetime): When the answer arrived.
    """

    player_id: str
    option_id: str
    at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class PlayerResult:
    """How one player did on a closed question.

    Attributes:
        player_id (str): The player.
        option_id (str | None): What they chose, or None if they didn't
            answer.
        correct (bool): Whether they were right.
    """

    player_id: str
    option_id: str | None
    correct: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class QuestionResult:
    """A closed question's results, which never change afterwards.

    Attributes:
        question_id (str): The question.
        player_results (tuple[PlayerResult, ...]): One for each player
            who was in the game when the question closed.
    """

    question_id: str
    player_results: tuple[PlayerResult, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class GameState:
    """Everything the rules need to know about a game.

    Scores aren't stored: they are counted from `results`, so the two
    can never disagree.

    Attributes:
        snapshot (GameSnapshot): The quiz and settings, fixed.
        phase (Phase): What the game is doing.
        version (int): Goes up by one with every change.
        players (tuple[Player, ...]): In the order they joined.
        round_index (int): The current round, from 0; in the lobby,
            the one to be played first.
        question_index (int): The current question within the round,
            from 0; during a round's intro, the one to be asked next.
        phase_started_at (datetime | None): When the current phase
            began, which its timer counts from; None in the lobby and
            once the game is over, when nothing is timed.
        answers (tuple[Answer, ...]): Answers to the current question,
            at most one for each player.
        results (tuple[QuestionResult, ...]): Every closed question's
            results, in the order they were asked.
    """

    snapshot: GameSnapshot
    phase: Phase = Phase.LOBBY
    version: int = 0
    players: tuple[Player, ...] = ()
    round_index: int = 0
    question_index: int = 0
    phase_started_at: datetime | None = None
    answers: tuple[Answer, ...] = ()
    results: tuple[QuestionResult, ...] = ()

    @property
    def current_round(self) -> Round:
        """Find the round at `round_index`.

        Returns:
            Round: The round. The phase says whether it has started.
        """
        return self.snapshot.rounds[self.round_index]

    @property
    def current_question(self) -> Question:
        """Find the question at `question_index` in the current round.

        Returns:
            Question: The question. The phase says whether it has been
                asked, so check that before showing it to anyone.
        """
        return self.current_round.questions[self.question_index]

    def player(self, player_id: str) -> Player | None:
        """Find a player by ID.

        Args:
            player_id (str): The ID to look for.

        Returns:
            Player | None: The player, or None if they haven't joined.
        """
        return next((player for player in self.players if player.player_id == player_id), None)

    def answer_from(self, player_id: str) -> Answer | None:
        """Find a player's answer to the current question.

        Args:
            player_id (str): The player's ID.

        Returns:
            Answer | None: Their latest answer, or None if they haven't
                answered.
        """
        return next((answer for answer in self.answers if answer.player_id == player_id), None)
