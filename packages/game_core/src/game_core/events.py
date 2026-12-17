"""What happened in a game, for everything outside the core.

Events hold opaque IDs and nicknames only, and never a player's extra
time.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar

from game_core.scoring import LeaderboardRow, OptionCount
from game_core.snapshot import GameSnapshot, Option
from game_core.state import PlayerResult


@dataclass(frozen=True, slots=True, kw_only=True)
class _Event:
    """What every event has in common.

    Attributes:
        type (str): The event's name on the event bus.
        game_id (str): The game.
        seq (int): The state's version after the input, so a game's
            events can be put in order.
        at (datetime): When it happened.
    """

    type: ClassVar[str]
    game_id: str
    seq: int
    at: datetime

    @property
    def key(self) -> str:
        """Identify the event, so consumers can ignore repeats.

        Returns:
            str: For example "game-1:4:question.opened". One input
                never causes two events of the same type.
        """
        return f"{self.game_id}:{self.seq}:{self.type}"


@dataclass(frozen=True, slots=True, kw_only=True)
class GameCreated(_Event):
    """The host opened a lobby. The first event of every game.

    It comes from whoever creates the game, not from `apply()`, and
    its `seq` is 0.

    Attributes:
        snapshot (GameSnapshot): The quiz, with its answers, so this
            event is for our own services and never for players.
    """

    type: ClassVar[str] = "game.created"
    snapshot: GameSnapshot


@dataclass(frozen=True, slots=True, kw_only=True)
class PlayerJoined(_Event):
    """Someone joined the game.

    Attributes:
        player_id (str): The player.
        nickname (str): Their nickname.
    """

    type: ClassVar[str] = "player.joined"
    player_id: str
    nickname: str


@dataclass(frozen=True, slots=True, kw_only=True)
class GameStarted(_Event):
    """The host started the game.

    Attributes:
        player_count (int): How many players were in the lobby.
    """

    type: ClassVar[str] = "game.started"
    player_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class RoundStarted(_Event):
    """A round's title is showing.

    Attributes:
        round_index (int): Which round, from 0.
        round_count (int): How many rounds there are.
        title (str): The round's title.
        category (str): Its category.
    """

    type: ClassVar[str] = "round.started"
    round_index: int
    round_count: int
    title: str
    category: str


@dataclass(frozen=True, slots=True, kw_only=True)
class QuestionOpened(_Event):
    """A question is showing. The right answer is not included.

    Attributes:
        round_index (int): Which round, from 0.
        question_index (int): Which question in it, from 0.
        question_id (str): The question.
        prompt (str): Its text.
        options (tuple[Option, ...]): Its options, in display order.
        closes_at (datetime | None): The deadline without extra time,
            or None if the host closes it.
    """

    type: ClassVar[str] = "question.opened"
    round_index: int
    question_index: int
    question_id: str
    prompt: str
    options: tuple[Option, ...]
    closes_at: datetime | None


@dataclass(frozen=True, slots=True, kw_only=True)
class AnswerSubmitted(_Event):
    """A player answered, or changed their answer.

    The option is left out, so nobody can tell who chose what.

    Attributes:
        player_id (str): The player.
        question_id (str): The question.
    """

    type: ClassVar[str] = "answer.submitted"
    player_id: str
    question_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class QuestionClosed(_Event):
    """A question closed and was marked.

    Attributes:
        question_id (str): The question.
        correct_option_id (str): The right option.
        option_counts (tuple[OptionCount, ...]): How many players chose
            each option.
        player_results (tuple[PlayerResult, ...]): How each player did.
        leaderboard (tuple[LeaderboardRow, ...]): The new standings.
    """

    type: ClassVar[str] = "question.closed"
    question_id: str
    correct_option_id: str
    option_counts: tuple[OptionCount, ...]
    player_results: tuple[PlayerResult, ...]
    leaderboard: tuple[LeaderboardRow, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class FinalStanding:
    """A player's final place, with what Django needs to save it.

    Attributes:
        player_id (str): The player.
        nickname (str): Their nickname.
        member_id (str | None): Their account, if they have one.
        score (int): Their final score.
        rank (int): Their final rank.
    """

    player_id: str
    nickname: str
    member_id: str | None
    score: int
    rank: int


@dataclass(frozen=True, slots=True, kw_only=True)
class GameFinished(_Event):
    """The last question has been revealed.

    Attributes:
        standings (tuple[FinalStanding, ...]): The final leaderboard.
        league_id (str | None): The league it counts towards, if any.
    """

    type: ClassVar[str] = "game.finished"
    standings: tuple[FinalStanding, ...]
    league_id: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class GameCancelled(_Event):
    """The game ended early.

    Attributes:
        reason (str): Why, for example "host_ended".
    """

    type: ClassVar[str] = "game.cancelled"
    reason: str


type GameEvent = (
    GameCreated
    | PlayerJoined
    | GameStarted
    | RoundStarted
    | QuestionOpened
    | AnswerSubmitted
    | QuestionClosed
    | GameFinished
    | GameCancelled
)
