"""A small helper that plays a game for the tests.

The game is played through `GameService` on the in-memory adapters, as
it would be for real. The helper counts time in seconds from the start,
and checks every input's effect on the store, the bus and the runner.
"""

import asyncio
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
from game_core.memory import (
    FakeClock,
    FakeRunner,
    MemoryEventBus,
    MemoryGameStore,
    NoBroadcaster,
)
from game_core.rules import Accepted, Refusal
from game_core.service import GameService
from game_core.snapshot import GameSnapshot
from game_core.state import TimeAllowance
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
    """Plays a stored game, one input at a time.

    Attributes:
        state (GameState): The game now.
        events (list[GameEvent]): Everything that has happened.
    """

    def __init__(self, snapshot: GameSnapshot) -> None:
        """Open the lobby.

        Args:
            snapshot (GameSnapshot): The game to play.
        """
        self._store = MemoryGameStore()
        self._bus = MemoryEventBus()
        self._runner = FakeRunner(FakeClock(START))
        self._service = GameService(
            store=self._store, bus=self._bus, runner=self._runner, broadcaster=NoBroadcaster()
        )
        self.state = asyncio.run(self._service.create(snapshot, START))
        self.events: list[GameEvent] = []

    def send(self, game_input: GameInput) -> Refusal | None:
        """Apply an input and keep the result.

        Args:
            game_input (GameInput): The input.

        Returns:
            Refusal | None: Why it was refused, or None if it wasn't.
        """
        game_id = self.state.snapshot.game_id
        published = len(self._bus.published)
        outcome = asyncio.run(self._service.apply(game_id, game_input))
        stored = asyncio.run(self._store.load(game_id))
        new_events = tuple(self._bus.published[published:])
        if not isinstance(outcome, Accepted):
            assert (stored, new_events) == (self.state, ())
            return outcome.reason
        assert (stored, new_events) == (outcome.state, outcome.events)
        assert self._runner.alarm(game_id) == next_deadline(outcome.state)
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
