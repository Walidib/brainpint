"""Tests for the game runner's alarms in Redis."""

from datetime import timedelta

import pytest
from game_driver import START, clock
from redis.asyncio import Redis

from brainpint_adapters import KEEP_FOR
from brainpint_adapters.redis_game_runner import MOST_AT_ONCE, PICK_UP_FOR, RedisGameRunner

pytestmark = pytest.mark.anyio


@pytest.fixture
def runner(redis: Redis, prefix: str) -> RedisGameRunner:
    """Start with no alarms set.

    Args:
        redis (Redis): An open client.
        prefix (str): The test's own key prefix.

    Returns:
        RedisGameRunner: The runner.
    """
    return RedisGameRunner(redis, prefix=prefix)


async def test_a_game_is_due_at_its_time_and_not_before(runner: RedisGameRunner) -> None:
    """A fraction of a millisecond is rounded up, never down.

    Args:
        runner (RedisGameRunner): No alarms set.
    """
    at = clock(10) + timedelta(microseconds=100)
    await runner.wake("g", at, version=1)

    assert await runner.pick_up(clock(10)) == []
    assert await runner.pick_up(clock(10.001)) == ["g"]


async def test_the_longest_overdue_comes_first(runner: RedisGameRunner) -> None:
    """Nobody waits longer than they must after a stall.

    Args:
        runner (RedisGameRunner): No alarms set.
    """
    for game_id, seconds in [("b", 2), ("c", 3), ("a", 1), ("later", 60)]:
        await runner.wake(game_id, clock(seconds), version=1)

    assert await runner.pick_up(clock(5)) == ["a", "b", "c"]


async def test_a_new_alarm_replaces_the_last(runner: RedisGameRunner) -> None:
    """An answer can bring it forward, and the end of a game stops it.

    Args:
        runner (RedisGameRunner): No alarms set.
    """
    await runner.wake("g", clock(20), version=1)
    await runner.wake("g", clock(5), version=2)
    assert await runner.pick_up(clock(6)) == ["g"]

    await runner.wake("g", None, version=3)

    assert await runner.pick_up(clock(1_000)) == []


@pytest.mark.parametrize("late", [clock(1), None])
async def test_an_old_alarm_is_ignored(runner: RedisGameRunner, late: object) -> None:
    """Two changes can arrive in the wrong order, even at version 10.

    Args:
        runner (RedisGameRunner): No alarms set.
        late (object): What version 9 asked for.
    """
    await runner.wake("g", clock(20), version=10)
    await runner.wake("g", late, version=9)  # type: ignore[arg-type]

    assert await runner.pick_up(clock(19)) == []
    assert await runner.pick_up(clock(20)) == ["g"]


async def test_a_game_picked_up_is_offered_again_if_nothing_happens(
    runner: RedisGameRunner,
) -> None:
    """The worker that took it may have crashed.

    Args:
        runner (RedisGameRunner): No alarms set.
    """
    await runner.wake("g", clock(0), version=1)
    assert await runner.pick_up(START) == ["g"]
    assert await runner.pick_up(START) == []

    assert await runner.pick_up(START + PICK_UP_FOR) == ["g"]


async def test_a_forgotten_game_is_never_offered(runner: RedisGameRunner) -> None:
    """Its game has expired.

    Args:
        runner (RedisGameRunner): No alarms set.
    """
    await runner.wake("g", clock(0), version=1)

    await runner.forget("g")

    assert await runner.pick_up(clock(100)) == []


async def test_a_crowd_is_taken_in_turns(runner: RedisGameRunner) -> None:
    """One worker doesn't take more than it can wake in time.

    Args:
        runner (RedisGameRunner): No alarms set.
    """
    for number in range(MOST_AT_ONCE + 1):
        await runner.wake(f"g{number}", clock(number / 1000), version=1)

    assert len(await runner.pick_up(clock(1))) == MOST_AT_ONCE
    assert await runner.pick_up(clock(1)) == [f"g{MOST_AT_ONCE}"]


async def test_nothing_is_kept_for_more_than_a_day(
    runner: RedisGameRunner, redis: Redis, prefix: str
) -> None:
    """The version goes when the game does.

    Args:
        runner (RedisGameRunner): No alarms set.
        redis (Redis): An open client.
        prefix (str): The test's own key prefix.
    """
    await runner.wake("g", None, version=1)

    (key,) = [key async for key in redis.scan_iter(f"{prefix}:*")]
    assert 0 < await redis.ttl(key) <= KEEP_FOR.total_seconds()
