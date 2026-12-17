"""Contract tests: what every adapter for a port must do.

To test an adapter, subclass its contract in a file named `test_*.py`
and write the fixtures. The Redis, Kafka and AWS adapters reuse these,
so they all promise the same things as the in-memory ones.
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace

import pytest
from game_driver import clock

from game_core.events import GameCreated, GameEvent, PlayerJoined
from game_core.ports import CodeTakenError, EventBus, GameStore, StaleGameError
from game_core.snapshot import GameSnapshot
from game_core.state import GameState, Player


class GameStoreContract(ABC):
    """What every game state store must do."""

    pytestmark = pytest.mark.anyio

    @pytest.fixture
    def anyio_backend(self) -> str:
        """Run the async tests on asyncio.

        Returns:
            str: The name anyio knows it by.
        """
        return "asyncio"

    @pytest.fixture
    @abstractmethod
    def store(self) -> GameStore:
        """Open an empty store.

        Returns:
            GameStore: The adapter to test.
        """

    async def test_a_new_game_can_be_loaded_and_found(
        self, store: GameStore, snapshot: GameSnapshot
    ) -> None:
        """What comes back is equal to what went in, in every detail.

        Args:
            store (GameStore): An empty store.
            snapshot (GameSnapshot): A playable game.
        """
        state = GameState(snapshot=snapshot)

        await store.create(state)

        assert await store.load("game-1") == state
        assert await store.find("ABCD") == "game-1"

    async def test_an_unknown_game_is_none(self, store: GameStore) -> None:
        """Looking for a game that isn't there isn't an error.

        Args:
            store (GameStore): An empty store.
        """
        assert await store.load("game-1") is None
        assert await store.find("ABCD") is None

    async def test_a_code_belongs_to_one_game(
        self, store: GameStore, snapshot: GameSnapshot
    ) -> None:
        """A clash is refused, and the first game isn't touched.

        Args:
            store (GameStore): An empty store.
            snapshot (GameSnapshot): A playable game.
        """
        state = GameState(snapshot=snapshot)
        await store.create(state)

        with pytest.raises(CodeTakenError):
            await store.create(GameState(snapshot=replace(snapshot, game_id="game-2")))
        with pytest.raises(CodeTakenError):
            await store.create(GameState(snapshot=replace(snapshot, code="WXYZ"), version=5))

        assert await store.load("game-1") == state
        assert await store.load("game-2") is None
        assert await store.find("ABCD") == "game-1"
        assert await store.find("WXYZ") is None

    async def test_a_save_replaces_the_version_it_came_from(
        self, store: GameStore, snapshot: GameSnapshot
    ) -> None:
        """The usual case: load, change, save.

        Args:
            store (GameStore): An empty store.
            snapshot (GameSnapshot): A playable game.
        """
        state = GameState(snapshot=snapshot)
        await store.create(state)
        sam = Player(player_id="p1", nickname="Zoë", time_allowance=50, member_id="m1")
        joined = replace(state, version=1, players=(sam,))

        await store.save(joined, replacing=0)

        assert await store.load("game-1") == joined

    async def test_a_save_from_an_old_version_is_refused(
        self, store: GameStore, snapshot: GameSnapshot
    ) -> None:
        """Otherwise it would wipe out what happened since.

        Args:
            store (GameStore): An empty store.
            snapshot (GameSnapshot): A playable game.
        """
        state = GameState(snapshot=snapshot)
        await store.create(state)
        newer = replace(state, version=1, players=(Player(player_id="p1", nickname="Sam"),))
        await store.save(newer, replacing=0)

        with pytest.raises(StaleGameError):
            await store.save(replace(state, version=1), replacing=0)

        assert await store.load("game-1") == newer

    async def test_a_missing_game_cannot_be_saved(
        self, store: GameStore, snapshot: GameSnapshot
    ) -> None:
        """A game that has expired must not come back to life.

        Args:
            store (GameStore): An empty store.
            snapshot (GameSnapshot): A playable game.
        """
        with pytest.raises(StaleGameError):
            await store.save(GameState(snapshot=snapshot, version=1), replacing=0)

        assert await store.load("game-1") is None

    async def test_only_one_of_many_saves_at_once_wins(
        self, store: GameStore, snapshot: GameSnapshot
    ) -> None:
        """The check and the save are one step, however many try.

        Args:
            store (GameStore): An empty store.
            snapshot (GameSnapshot): A playable game.
        """
        state = GameState(snapshot=snapshot)
        await store.create(state)
        rivals = [
            replace(state, version=1, players=(Player(player_id=f"p{n}", nickname=f"P{n}"),))
            for n in range(20)
        ]

        results = await asyncio.gather(
            *(store.save(rival, replacing=0) for rival in rivals), return_exceptions=True
        )

        winners = [rival for rival, result in zip(rivals, results, strict=True) if result is None]
        losers = [result for result in results if result is not None]
        assert len(winners) == 1
        assert {type(loser) for loser in losers} == {StaleGameError}
        assert await store.load("game-1") == winners[0]


# Reads back what has been published to a bus so far.
type ReadEvents = Callable[[], Awaitable[Sequence[GameEvent]]]


class EventBusContract(ABC):
    """What every event bus must do."""

    pytestmark = pytest.mark.anyio

    @pytest.fixture
    def anyio_backend(self) -> str:
        """Run the async tests on asyncio.

        Returns:
            str: The name anyio knows it by.
        """
        return "asyncio"

    @pytest.fixture
    @abstractmethod
    def bus(self) -> EventBus:
        """Open a bus nothing has been published to.

        Returns:
            EventBus: The adapter to test.
        """

    @pytest.fixture
    @abstractmethod
    def read_events(self, bus: EventBus) -> ReadEvents:
        """Listen to the bus, as a consumer would.

        Args:
            bus (EventBus): The adapter to test.

        Returns:
            ReadEvents: Gives every event a consumer has received.
        """

    async def test_events_arrive_whole_and_in_order(
        self, bus: EventBus, read_events: ReadEvents, snapshot: GameSnapshot
    ) -> None:
        """Across several calls, and with every detail.

        Args:
            bus (EventBus): An empty bus.
            read_events (ReadEvents): Reads what has been received.
            snapshot (GameSnapshot): A playable game.
        """
        created = GameCreated(game_id="game-1", seq=0, at=clock(0), snapshot=snapshot)
        joined = [
            PlayerJoined(
                game_id="game-1", seq=n, at=clock(n), player_id=f"p{n}", nickname=f"Zoë {n}"
            )
            for n in (1, 2, 3)
        ]

        await bus.publish([created])
        await bus.publish(joined)

        # A repeat is allowed, so compare them as a consumer would.
        received = {event.key: event for event in await read_events()}
        assert list(received.values()) == [created, *joined]

    async def test_publishing_nothing_is_fine(
        self, bus: EventBus, read_events: ReadEvents
    ) -> None:
        """Callers don't have to check for an empty list.

        Args:
            bus (EventBus): An empty bus.
            read_events (ReadEvents): Reads what has been received.
        """
        await bus.publish(())

        assert list(await read_events()) == []
