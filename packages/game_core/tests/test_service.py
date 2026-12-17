"""Tests for GameService: a stored game, played through the ports."""

import asyncio
from dataclasses import replace
from datetime import datetime

import pytest
from game_driver import clock

from game_core.events import GameCreated, GameFinished, QuestionClosed
from game_core.inputs import JoinGame, StartGame, SubmitAnswer, Tick
from game_core.memory import FakeClock, FakeRunner, MemoryEventBus, MemoryGameStore
from game_core.ports import CodeTakenError, StaleGameError
from game_core.rules import Accepted, Refusal, Rejected
from game_core.service import (
    LONGEST_PAUSE_SECONDS,
    MAX_ATTEMPTS,
    GameNotFoundError,
    GameService,
)
from game_core.snapshot import GameSnapshot
from game_core.state import GameState, Phase

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    """Run the async tests on asyncio.

    Returns:
        str: The name anyio knows it by.
    """
    return "asyncio"


class BusyStore(MemoryGameStore):
    """A store with a gap between loading and saving, like a real one.

    Attributes:
        refusals (int): How many saves were refused as out of date.
    """

    def __init__(self) -> None:
        """Start with no games and no refusals."""
        super().__init__()
        self.refusals = 0

    async def load(self, game_id: str) -> GameState | None:
        """Load a game, then let every other task run.

        Args:
            game_id (str): The game's ID.

        Returns:
            GameState | None: The game, perhaps already out of date.
        """
        state = await super().load(game_id)
        await asyncio.sleep(0)
        return state

    async def save(self, state: GameState, *, replacing: int) -> None:
        """Save a game, counting the refusals.

        Args:
            state (GameState): The game to save.
            replacing (int): The version that was loaded.

        Raises:
            StaleGameError: If another version is stored.
        """
        try:
            await super().save(state, replacing=replacing)
        except StaleGameError:
            self.refusals += 1
            raise


class NotedBroadcaster:
    """Remembers what it was told.

    Attributes:
        versions (list[int]): The version of each change.
    """

    def __init__(self) -> None:
        """Start with nothing noted."""
        self.versions: list[int] = []

    async def changed(self, game_id: str, *, version: int) -> None:
        """Note a change.

        Args:
            game_id (str): The game.
            version (int): Its new version.
        """
        self.versions.append(version)


class Table:
    """A game service, with its adapters in easy reach.

    Attributes:
        store (BusyStore): Where the games are.
        bus (MemoryEventBus): What has been published.
        runner (FakeRunner): The alarms.
        broadcaster (NotedBroadcaster): What screens were told.
        service (GameService): The service.
    """

    def __init__(self) -> None:
        """Lay out a new table, with the clock at 0 seconds."""
        self.store = BusyStore()
        self.bus = MemoryEventBus()
        self.runner = FakeRunner(FakeClock(clock(0)))
        self.broadcaster = NotedBroadcaster()
        self.service = GameService(
            store=self.store, bus=self.bus, runner=self.runner, broadcaster=self.broadcaster
        )

    async def game(self) -> GameState:
        """Load the test game.

        Returns:
            GameState: The game as it is stored.
        """
        state = await self.store.load("game-1")
        assert state is not None
        return state


@pytest.fixture
def table() -> Table:
    """Lay out a service with in-memory adapters.

    Returns:
        Table: The service and its adapters.
    """
    return Table()


def join(player_id: str) -> JoinGame:
    """Ask to join at 0 seconds.

    Args:
        player_id (str): Who, used as their nickname too.

    Returns:
        JoinGame: The input.
    """
    return JoinGame(at=clock(0), player_id=player_id, nickname=player_id)


def answer(player_id: str, at: datetime) -> SubmitAnswer:
    """Give the right answer to the first question.

    Args:
        player_id (str): Who.
        at (datetime): When.

    Returns:
        SubmitAnswer: The input.
    """
    return SubmitAnswer(at=at, player_id=player_id, question_id="q1", option_id="a")


async def test_a_new_game_is_stored_and_announced(table: Table, snapshot: GameSnapshot) -> None:
    """Nothing is announced if the code is already taken.

    Args:
        table (Table): The service.
        snapshot (GameSnapshot): A playable game.
    """
    state = await table.service.create(snapshot, clock(0))

    assert await table.game() == state
    assert table.bus.published == [
        GameCreated(game_id="game-1", seq=0, at=clock(0), snapshot=snapshot)
    ]
    with pytest.raises(CodeTakenError):
        await table.service.create(replace(snapshot, game_id="game-2"), clock(1))
    assert len(table.bus.published) == 1


async def test_a_change_is_saved_timed_published_and_broadcast(
    table: Table, snapshot: GameSnapshot
) -> None:
    """All four happen for an accepted input.

    Args:
        table (Table): The service.
        snapshot (GameSnapshot): A playable game.
    """
    await table.service.create(snapshot, clock(0))
    await table.service.apply("game-1", join("p1"))

    outcome = await table.service.apply("game-1", StartGame(at=clock(2)))

    assert isinstance(outcome, Accepted)
    assert await table.game() == outcome.state
    assert table.runner.alarm("game-1") == clock(7)
    assert table.bus.published[-2:] == list(outcome.events)
    assert table.broadcaster.versions == [1, 2]


async def test_a_refusal_or_no_change_tells_nobody(table: Table, snapshot: GameSnapshot) -> None:
    """The game, the events and the screens are left alone.

    Args:
        table (Table): The service.
        snapshot (GameSnapshot): A playable game.
    """
    await table.service.create(snapshot, clock(0))

    refused = await table.service.apply("game-1", StartGame(at=clock(1)))
    unchanged = await table.service.apply("game-1", Tick(at=clock(1)))

    assert refused == Rejected(Refusal.NO_PLAYERS)
    assert unchanged == Accepted(await table.game())
    assert (await table.game()).version == 0
    assert len(table.bus.published) == 1
    assert table.broadcaster.versions == []


async def test_an_unknown_game_is_an_error(table: Table) -> None:
    """The game API will answer 404.

    Args:
        table (Table): The service.
    """
    with pytest.raises(GameNotFoundError):
        await table.service.apply("nope", Tick(at=clock(0)))


async def test_answers_at_the_same_moment_all_count(table: Table, snapshot: GameSnapshot) -> None:
    """Forty phones load the same version, and nobody is lost.

    Args:
        table (Table): The service.
        snapshot (GameSnapshot): A playable game.
    """
    players = [f"p{number}" for number in range(40)]
    settings = replace(snapshot.settings, max_players=40)
    await table.service.create(replace(snapshot, settings=settings), clock(0))
    await asyncio.gather(*(table.service.apply("game-1", join(player)) for player in players))
    await table.service.apply("game-1", StartGame(at=clock(0)))
    await table.runner.run_until(clock(5), table.service.wake)

    outcomes = await asyncio.gather(
        *(table.service.apply("game-1", answer(player, clock(6))) for player in players)
    )

    assert all(isinstance(outcome, Accepted) for outcome in outcomes)
    assert {given.player_id for given in (await table.game()).answers} == set(players)
    assert table.store.refusals > 0
    assert len({event.key for event in table.bus.published}) == len(table.bus.published)
    # Everyone has answered, so the alarm is 3 seconds away.
    assert table.runner.alarm("game-1") == clock(9)


async def test_the_last_place_goes_to_one_player(table: Table, snapshot: GameSnapshot) -> None:
    """Trying again gives the loser the true answer: it's full.

    Args:
        table (Table): The service.
        snapshot (GameSnapshot): A playable game.
    """
    settings = replace(snapshot.settings, max_players=1)
    await table.service.create(replace(snapshot, settings=settings), clock(0))

    outcomes = await asyncio.gather(
        table.service.apply("game-1", join("p1")), table.service.apply("game-1", join("p2"))
    )

    assert sorted(type(outcome).__name__ for outcome in outcomes) == ["Accepted", "Rejected"]
    assert Rejected(Refusal.GAME_FULL) in outcomes


async def test_it_gives_up_if_a_save_never_works(
    table: Table, snapshot: GameSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Better an error than trying for ever.

    Args:
        table (Table): The service.
        snapshot (GameSnapshot): A playable game.
        monkeypatch (pytest.MonkeyPatch): Breaks the store.
    """

    async def refuse(state: GameState, *, replacing: int) -> None:
        """Refuse every save.

        Args:
            state (GameState): The game.
            replacing (int): The version that was loaded.

        Raises:
            StaleGameError: Always.
        """
        raise StaleGameError(state.snapshot.game_id)

    pauses: list[float] = []

    async def pause(seconds: float) -> None:
        """Note a pause, without waiting.

        Args:
            seconds (float): How long it would have been.
        """
        if seconds:  # The store in memory gives way with sleep(0).
            pauses.append(seconds)

    await table.service.create(snapshot, clock(0))
    monkeypatch.setattr(table.store, "save", refuse)
    monkeypatch.setattr("game_core.service.asyncio.sleep", pause)

    with pytest.raises(StaleGameError):
        await table.service.apply("game-1", join("p1"))

    # Each pause is different, so two servers can't stay in step.
    assert len(set(pauses)) == len(pauses) == MAX_ATTEMPTS
    assert max(pauses) <= LONGEST_PAUSE_SECONDS


async def test_an_early_tick_sets_the_alarm_again(table: Table, snapshot: GameSnapshot) -> None:
    """If two servers' clocks disagree, the game mustn't get stuck.

    Args:
        table (Table): The service.
        snapshot (GameSnapshot): A playable game.
    """
    await table.service.create(snapshot, clock(0))
    await table.service.apply("game-1", join("p1"))
    started = await table.service.apply("game-1", StartGame(at=clock(0)))
    assert isinstance(started, Accepted)
    # The runner has used up its alarm...
    await table.runner.wake("game-1", None, version=started.state.version)

    # ...but by the game's reckoning it is a second too soon.
    await table.service.wake("game-1", clock(4))

    assert table.runner.alarm("game-1") == clock(5)


async def test_a_timed_game_plays_itself(table: Table, snapshot: GameSnapshot) -> None:
    """After the start, the runner alone carries it to the end.

    Args:
        table (Table): The service.
        snapshot (GameSnapshot): A playable game.
    """
    await table.service.create(snapshot, clock(0))
    await table.service.apply("game-1", join("p1"))
    await table.service.apply("game-1", join("p2"))
    await table.service.apply("game-1", StartGame(at=clock(0)))
    await table.runner.run_until(clock(6), table.service.wake)
    await table.service.apply("game-1", answer("p1", clock(6)))

    await table.runner.run_until(clock(1_000), table.service.wake)

    assert (await table.game()).phase is Phase.FINISHED
    finished = table.bus.published[-1]
    assert isinstance(finished, GameFinished)
    # Two intros of 5 seconds, 3 questions of 20 + 8, 1 leaderboard.
    assert finished.at == clock(102)
    assert [(each.player_id, each.score) for each in finished.standings] == [("p1", 1), ("p2", 0)]
    assert sum(isinstance(event, QuestionClosed) for event in table.bus.published) == 3
    assert table.runner.alarm("game-1") is None
