"""A small helper that plays a game for the tests.

It keeps the current state, counts time in seconds from the start, and
checks on every input that the version went up exactly when it should.
"""

from datetime import UTC, datetime, timedelta

from game_core.events import GameEvent
from game_core.inputs import (
    Advance,
    EndGame,
    GameInput,
    JoinGame,
    StartGame,
    SubmitAnswer,
    Tick,
)
from game_core.rules import Accepted, Refusal, apply
from game_core.snapshot import GameSnapshot
from game_core.state import GameState, TimeAllowance
from game_core.timing import next_deadline

START = datetime(2026, 12, 14, 20, 0, tzinfo=UTC)


def clock(seconds: float) -> datetime:
    """Turn seconds into a time.

    Args:
        seconds (float): Seconds since the start of the test.

    Returns:
        datetime: The time.
    """
    return START + timedelta(seconds=seconds)


class Driver:
    """Plays a game, one input at a time.

    Attributes:
        state (GameState): The game now.
        events (list[GameEvent]): Everything that has happened.
    """

    def __init__(self, snapshot: GameSnapshot) -> None:
        """Open the lobby.

        Args:
            snapshot (GameSnapshot): The game to play.
        """
        self.state = GameState(snapshot=snapshot)
        self.events: list[GameEvent] = []

    def send(self, game_input: GameInput) -> Refusal | None:
        """Apply an input and keep the result.

        Args:
            game_input (GameInput): The input.

        Returns:
            Refusal | None: Why it was refused, or None if it wasn't.
        """
        outcome = apply(self.state, game_input)
        if not isinstance(outcome, Accepted):
            return outcome.reason
        if outcome.state is self.state:
            assert outcome.events == ()
        else:
            assert outcome.state.version == self.state.version + 1
            assert all(event.seq == outcome.state.version for event in outcome.events)
        self.state = outcome.state
        self.events.extend(outcome.events)
        return None

    def join(
        self,
        player_id: str,
        at: float = 0,
        *,
        nickname: str | None = None,
        extra: TimeAllowance = 0,
        member_id: str | None = None,
    ) -> Refusal | None:
        """Add a player.

        Args:
            player_id (str): Their ID.
            at (float): When, in seconds.
            nickname (str | None): Their nickname, or None to use the
                ID.
            extra (TimeAllowance): Their extra time.
            member_id (str | None): Their account.

        Returns:
            Refusal | None: Why they were refused, if they were.
        """
        return self.send(
            JoinGame(
                at=clock(at),
                player_id=player_id,
                nickname=player_id if nickname is None else nickname,
                time_allowance=extra,
                member_id=member_id,
            )
        )

    def start(self, at: float = 0) -> Refusal | None:
        """Start the game.

        Args:
            at (float): When, in seconds.

        Returns:
            Refusal | None: Why it was refused, if it was.
        """
        return self.send(StartGame(at=clock(at)))

    def answer(
        self, player_id: str, option_id: str, at: float, question_id: str | None = None
    ) -> Refusal | None:
        """Answer a question.

        Args:
            player_id (str): Who answers.
            option_id (str): What they choose.
            at (float): When, in seconds.
            question_id (str | None): The question, or None for the
                current one.

        Returns:
            Refusal | None: Why it was refused, if it was.
        """
        return self.send(
            SubmitAnswer(
                at=clock(at),
                player_id=player_id,
                question_id=question_id or self.state.current_question.question_id,
                option_id=option_id,
            )
        )

    def tick(self, at: float) -> None:
        """Let time pass. A tick is never refused.

        Args:
            at (float): The time now, in seconds.
        """
        assert self.send(Tick(at=clock(at))) is None

    def advance(self, at: float = 0) -> Refusal | None:
        """Move the game on as the host.

        Args:
            at (float): When, in seconds.

        Returns:
            Refusal | None: Why it was refused, if it was.
        """
        return self.send(Advance(at=clock(at)))

    def end(self, at: float = 0) -> Refusal | None:
        """End the game early.

        Args:
            at (float): When, in seconds.

        Returns:
            Refusal | None: Why it was refused, if it was.
        """
        return self.send(EndGame(at=clock(at)))

    def due(self) -> float | None:
        """Say when the game next moves on by itself.

        Returns:
            float | None: Seconds since the start, or None.
        """
        deadline = next_deadline(self.state)
        return None if deadline is None else (deadline - START).total_seconds()

    def event_types(self) -> list[str]:
        """List the types of the events so far.

        Returns:
            list[str]: For example ["player.joined", "game.started"].
        """
        return [event.type for event in self.events]
