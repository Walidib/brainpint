"""Tests for the Redis adapters, starting with the contracts."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta

import pytest
from adapter_contracts import EventBusContract, GameStoreContract, ReadEvents
from game_driver import START, clock
from redis.asyncio import Redis

from brainpint_adapters import KEEP_FOR
from brainpint_adapters.codec import decode_event, encode_event
from brainpint_adapters.redis_event_bus import EVENT_FIELD, RedisEventBus
from brainpint_adapters.redis_game_store import LONGEST_PAUSE_SECONDS, RedisGameStore
from game_core.events import GameEvent, GameFinished, PlayerJoined
from game_core.inputs import JoinGame, StartGame
from game_core.memory import FakeClock, FakeRunner, NoBroadcaster
from game_core.ports import EventBus, GameStore, StaleGameError
from game_core.service import GameService
from game_core.snapshot import GameSnapshot
from game_core.state import GameState, Phase

A_DAY = int(KEEP_FOR.total_seconds())


async def read_stream(redis: Redis, stream: str) -> list[GameEvent]:
    """Read a stream from the beginning.

    Args:
        redis (Redis): An open client.
        stream (str): The stream's key.

    Returns:
        list[GameEvent]: Its events, in order.
    """
    entries: list[tuple[bytes, dict[bytes, bytes]]] = await redis.xrange(stream)  # type: ignore[assignment]
    return [decode_event(fields[EVENT_FIELD]) for _, fields in entries]


class TestRedisGameStore(GameStoreContract):
    """The Redis store keeps the contract, and forgets old games."""

    @pytest.fixture
    def store(self, redis: Redis, prefix: str) -> GameStore:
        """Open an empty store.

        Args:
            redis (Redis): An open client.
            prefix (str): The test's own key prefix.

        Returns:
            GameStore: The Redis one.
        """
        return RedisGameStore(redis, prefix=prefix)

    async def test_a_game_expires_a_day_after_its_last_change(
        self, store: GameStore, redis: Redis, prefix: str, snapshot: GameSnapshot
    ) -> None:
        """Saving starts the day again, for the game and its code.

        Args:
            store (GameStore): An empty store.
            redis (Redis): An open client.
            prefix (str): The test's own key prefix.
            snapshot (GameSnapshot): A playable game.
        """
        keys = [f"{prefix}:game:game-1", f"{prefix}:code:ABCD"]
        await store.create(GameState(snapshot=snapshot))
        for key in keys:
            assert A_DAY - 60 < await redis.ttl(key) <= A_DAY
            await redis.expire(key, 100)

        await store.save(GameState(snapshot=snapshot, version=1), replacing=0)

        for key in keys:
            assert A_DAY - 60 < await redis.ttl(key) <= A_DAY


class TestRedisEventBus(EventBusContract):
    """The Redis stream keeps the contract, and forgets old events."""

    @pytest.fixture
    def bus(self, redis: Redis, prefix: str) -> EventBus:
        """Open a bus nothing has been published to.

        Args:
            redis (Redis): An open client.
            prefix (str): The test's own key prefix.

        Returns:
            EventBus: The Redis one.
        """
        return RedisEventBus(redis, prefix=prefix)

    @pytest.fixture
    def read_events(self, bus: EventBus, redis: Redis) -> ReadEvents:
        """Read the stream, as a consumer would.

        Args:
            bus (EventBus): The Redis bus.
            redis (Redis): An open client.

        Returns:
            ReadEvents: Gives every event in the stream.
        """
        assert isinstance(bus, RedisEventBus)
        stream = bus.stream

        async def read() -> Sequence[GameEvent]:
            """Read every event so far.

            Returns:
                Sequence[GameEvent]: The events, in order.
            """
            return await read_stream(redis, stream)

        return read

    async def test_old_events_are_removed(
        self, bus: EventBus, read_events: ReadEvents, redis: Redis, prefix: str
    ) -> None:
        """They hold nicknames, which we don't keep.

        Args:
            bus (EventBus): An empty bus.
            read_events (ReadEvents): Reads what has been received.
            redis (Redis): An open client.
            prefix (str): The test's own key prefix.
        """
        old, new = (
            PlayerJoined(game_id="g", seq=n, at=clock(n), player_id=f"p{n}", nickname=f"P{n}")
            for n in (1, 2)
        )
        seconds, _ = await redis.time()
        too_old = int((seconds - timedelta(hours=25).total_seconds()) * 1000)
        await redis.xadd(f"{prefix}:events", {EVENT_FIELD: encode_event(old)}, id=f"{too_old}-0")

        await bus.publish([new])

        assert list(await read_events()) == [new]
        assert A_DAY - 60 < await redis.ttl(f"{prefix}:events") <= A_DAY


@pytest.mark.anyio
async def test_a_whole_game_is_played_on_redis(
    redis: Redis, prefix: str, snapshot: GameSnapshot
) -> None:
    """Only the timers are fake; the store and the bus are real.

    Args:
        redis (Redis): An open client.
        prefix (str): The test's own key prefix.
        snapshot (GameSnapshot): A playable game.
    """
    store, bus = RedisGameStore(redis, prefix=prefix), RedisEventBus(redis, prefix=prefix)
    runner = FakeRunner(FakeClock(START))
    service = GameService(store=store, bus=bus, runner=runner, broadcaster=NoBroadcaster())
    await service.create(snapshot, START)
    await service.apply("game-1", JoinGame(at=START, player_id="p1", nickname="Zoë"))
    await service.apply("game-1", StartGame(at=START))

    await runner.run_until(clock(1_000), service.wake)

    final = await store.load("game-1")
    assert final is not None
    assert final.phase is Phase.FINISHED
    events = await read_stream(redis, bus.stream)
    assert [event.seq for event in events] == sorted(event.seq for event in events)
    assert events[0].type == "game.created"
    assert isinstance(events[-1], GameFinished)


@pytest.mark.anyio
async def test_losing_a_race_is_followed_by_a_random_pause(
    redis: Redis, prefix: str, snapshot: GameSnapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every pause differs, so two servers can't stay in step.

    Args:
        redis (Redis): An open client.
        prefix (str): The test's own key prefix.
        snapshot (GameSnapshot): A playable game.
        monkeypatch (pytest.MonkeyPatch): Notes pauses, and skips them.
    """
    pauses: list[float] = []

    async def pause(seconds: float) -> None:
        """Note a pause, without waiting.

        Args:
            seconds (float): How long it would have been.
        """
        pauses.append(seconds)

    store = RedisGameStore(redis, prefix=prefix)
    state = GameState(snapshot=snapshot)
    await store.create(state)
    monkeypatch.setattr("asyncio.sleep", pause)

    for _ in range(10):
        with pytest.raises(StaleGameError):
            await store.save(replace(state, version=2), replacing=1)

    pauses = [each for each in pauses if each]
    assert len(set(pauses)) == 10
    assert max(pauses) <= LONGEST_PAUSE_SECONDS
