"""Everything that can be asked of a game.

Each input says when it happened (`at`), because the core never reads
a clock.
"""

from dataclasses import dataclass
from datetime import datetime

from game_core.state import TimeAllowance


@dataclass(frozen=True, slots=True, kw_only=True)
class _Input:
    """What every input has in common.

    Attributes:
        at (datetime): When it happened, with a time zone.
    """

    at: datetime

    def __post_init__(self) -> None:
        """Check the time has a time zone.

        Raises:
            ValueError: If it doesn't, as it couldn't be compared
                safely with the game's deadlines.
        """
        if self.at.tzinfo is None:
            raise ValueError("An input's time needs a time zone.")


@dataclass(frozen=True, slots=True, kw_only=True)
class JoinGame(_Input):
    """Someone wants to play.

    Attributes:
        player_id (str): An opaque ID chosen by the game API.
        nickname (str): The name they typed.
        time_allowance (TimeAllowance): Their extra time.
        member_id (str | None): Their account, if they have one.
    """

    player_id: str
    nickname: str
    time_allowance: TimeAllowance = 0
    member_id: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class StartGame(_Input):
    """The host starts the game."""


@dataclass(frozen=True, slots=True, kw_only=True)
class SubmitAnswer(_Input):
    """A player chooses an option, or changes their mind.

    Attributes:
        player_id (str): Who is answering.
        question_id (str): The question they were shown.
        option_id (str): The option they chose.
    """

    player_id: str
    question_id: str
    option_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Tick(_Input):
    """Time has passed. Sent by the runner; harmless if early."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Advance(_Input):
    """The host moves the game on, where the pacing lets them."""


@dataclass(frozen=True, slots=True, kw_only=True)
class EndGame(_Input):
    """The host ends the game early."""


type GameInput = JoinGame | StartGame | SubmitAnswer | Tick | Advance | EndGame
