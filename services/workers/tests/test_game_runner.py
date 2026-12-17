"""Tests for the game runner, mostly on a fake clock."""

import asyncio
import logging
import os
import signal
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anyio
import pytest
from game_driver import START, clock
from game_strategies import playable_snapshot
from redis.asyncio import Redis
from redis.exceptions import RedisError

from brainpint_adapters.redis_event_bus import RedisEventBus
from brainpint_adapters.redis_game_runner import PICK_UP_FOR, RedisGameRunner
from brainpint_adapters.redis_game_store import RedisGameStore
from game_core.inputs import JoinGame, StartGame, SubmitAnswer
from game_core.memory import FakeClock
from game_core.service import GameService
from game_core.state import GameState, Phase
from workers.game_runner import LOOK_EVERY_SECONDS, GameWaker, run_until
from workers.settings import Settings

pytestmark = pytest.mark.anyio


async def begin(games: GameService, game_id: str = "game-1", at: datetime = START) -> None:
    """Open a game, let two players in and begin it.

    Args:
        games (GameService): Changes games.
        game_id (str): The game's ID.
        at (datetime): When it begins.
    """
    await games.create(replace(playable_snapshot(), game_id=game_id, code=game_id), at)
    for player_id in ("zoe", "sam"):
        await games.apply(game_id, JoinGame(at=at, player_id=player_id, nickname=player_id))
    await games.apply(game_id, StartGame(at=at))


async def load(redis: Redis, settings: Settings, game_id: str = "game-1") -> GameState:
    """Look at a stored game.

    Args:
        redis (Redis): An open client.
        settings (Settings): Has the key prefix.
        game_id (str): The game's ID.

    Returns:
        GameState: The game.
    """
    state = await RedisGameStore(redis, prefix=settings.redis_prefix).load(game_id)
    assert state is not None
    return state


async def appears(path: Path) -> None:
    """Wait for a file that the worker makes.

    Args:
        path (Path): The file.
    """
    while not await anyio.Path(path).exists():  # noqa: ASYNC110 (it may be another process)
        await asyncio.sleep(0.02)


async def test_a_game_runs_from_start_to_finish_on_its_own(
    waker: GameWaker, games: GameService, redis: Redis, settings: Settings
) -> None:
    """The "done when" of BP-033: nobody does anything but answer.

    Args:
        waker (GameWaker): The worker.
        games (GameService): Changes games.
        redis (Redis): An open client.
        settings (Settings): Has the key prefix.
    """
    await begin(games)
    time, stop, phases = FakeClock(START), asyncio.Event(), [(Phase.ROUND_INTRO, 0.0)]

    async def pause() -> None:
        """Move the clock, note what changed, and answer question 1."""
        state = await load(redis, settings)
        if state.phase is not phases[-1][0]:
            phases.append((state.phase, (time.now() - START).total_seconds()))
            if phases[-1] == (Phase.QUESTION_OPEN, 5.0):
                for player_id, option_id in (("zoe", "a"), ("sam", "b")):
                    chosen = SubmitAnswer(
                        at=time.now(), player_id=player_id, question_id="q1", option_id=option_id
                    )
                    await games.apply("game-1", chosen)
        if state.phase.is_over:
            stop.set()
        time.move_to(time.now() + timedelta(seconds=LOOK_EVERY_SECONDS))

    await waker.run(stop, now=time.now, pause=pause, beat=lambda: None)

    intro, opened, closed = Phase.ROUND_INTRO, Phase.QUESTION_OPEN, Phase.QUESTION_CLOSED
    assert phases == [
        (intro, 0),
        (opened, 5),
        (closed, 8),  # Everyone has answered, so it closes 3 s later.
        (opened, 16),
        (closed, 36),  # Nobody answers, so it takes the full 20 s.
        (intro, 52),  # The leaderboard showed for 8 s more.
        (opened, 57),
        (closed, 77),
        (Phase.FINISHED, 85),
    ]
    final = await load(redis, settings)
    assert [len(result.player_results) for result in final.results] == [2, 2, 2]
    # Nothing is left to wake.
    assert await redis.zcard(f"{settings.redis_prefix}:alarms") == 0


async def test_a_worker_that_restarts_carries_on(
    waker: GameWaker, games: GameService, redis: Redis, settings: Settings
) -> None:
    """The first dies just after picking the game up.

    Args:
        waker (GameWaker): The worker that takes over.
        games (GameService): Changes games.
        redis (Redis): An open client.
        settings (Settings): Has the key prefix.
    """
    await begin(games)
    doomed = RedisGameRunner(redis, prefix=settings.redis_prefix)
    assert await doomed.pick_up(clock(5)) == ["game-1"]

    await waker.wake_due(clock(5))
    assert (await load(redis, settings)).phase is Phase.ROUND_INTRO

    await waker.wake_due(clock(5) + PICK_UP_FOR)
    assert (await load(redis, settings)).phase is Phase.QUESTION_OPEN


async def test_two_workers_can_run_at_once(
    waker: GameWaker, games: GameService, redis: Redis, settings: Settings
) -> None:
    """Each game moves on once, and every event is published once.

    Args:
        waker (GameWaker): One worker.
        games (GameService): Changes games.
        redis (Redis): An open client.
        settings (Settings): Has the key prefix.
    """
    names = [f"g{number}" for number in range(10)]
    for name in names:
        await begin(games, name)
    other = GameWaker(games=games, alarms=RedisGameRunner(redis, prefix=settings.redis_prefix))

    await asyncio.gather(waker.wake_due(clock(5)), other.wake_due(clock(5)))

    for name in names:
        state = await load(redis, settings, name)
        assert (state.phase, state.version) == (Phase.QUESTION_OPEN, 4)
    stream = RedisEventBus(redis, prefix=settings.redis_prefix).stream
    assert await redis.xlen(stream) == len(names) * 6


async def test_one_broken_game_does_not_stop_the_others(
    waker: GameWaker,
    games: GameService,
    redis: Redis,
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """It is logged without the game's contents, and tried again.

    Args:
        waker (GameWaker): The worker.
        games (GameService): Changes games.
        redis (Redis): An open client.
        settings (Settings): Has the key prefix.
        caplog (pytest.LogCaptureFixture): Catches the log.
    """
    await begin(games, "broken")
    await begin(games, "fine")
    damaged = '{"players": "zoe"}'
    await redis.hset(f"{settings.redis_prefix}:game:broken", "state", damaged)

    await waker.wake_due(clock(5))

    assert (await load(redis, settings, "fine")).phase is Phase.QUESTION_OPEN
    assert "Game broken couldn't be woken: ValidationError" in caplog.text
    assert "zoe" not in caplog.text
    again = RedisGameRunner(redis, prefix=settings.redis_prefix)
    assert await again.pick_up(clock(5) + PICK_UP_FOR) == ["broken"]


async def test_a_game_that_has_expired_is_dropped(
    waker: GameWaker, games: GameService, redis: Redis, settings: Settings
) -> None:
    """Otherwise it would be picked up for ever.

    Args:
        waker (GameWaker): The worker.
        games (GameService): Changes games.
        redis (Redis): An open client.
        settings (Settings): Has the key prefix.
    """
    await begin(games)
    await redis.delete(f"{settings.redis_prefix}:game:game-1")

    await waker.wake_due(clock(5))

    assert await redis.zcard(f"{settings.redis_prefix}:alarms") == 0


async def test_it_waits_for_a_redis_that_is_down(caplog: pytest.LogCaptureFixture) -> None:
    """It says so once, shows no sign of life, then carries on.

    Args:
        caplog (pytest.LogCaptureFixture): Catches the log.
    """
    caplog.set_level(logging.INFO)
    stop, looks, beats = asyncio.Event(), 0, 0

    class Flaky(GameWaker):
        """A worker whose Redis is away for the first three looks."""

        async def wake_due(self, now: datetime) -> None:
            """Fail three times, then work.

            Args:
                now (datetime): The time now.

            Raises:
                RedisError: The first three times.
            """
            nonlocal looks
            looks += 1
            if looks <= 3:
                raise RedisError

    async def pause() -> None:
        """Stop after five looks."""
        if looks == 5:
            stop.set()

    def beat() -> None:
        """Count the signs of life."""
        nonlocal beats
        beats += 1

    waker = Flaky(games=None, alarms=None)  # type: ignore[arg-type]
    await waker.run(stop, now=lambda: START, pause=pause, beat=beat)

    assert (looks, beats) == (5, 2)
    assert caplog.text.count("can't be reached") == 1
    assert caplog.text.count("can be reached again") == 1


async def test_it_runs_on_real_time_and_stops_at_once(
    games: GameService, redis: Redis, settings: Settings
) -> None:
    """A game that is overdue is woken within a moment.

    Args:
        games (GameService): Changes games.
        redis (Redis): An open client.
        settings (Settings): Has the key prefix.
    """
    await begin(games, at=datetime.now(UTC) - timedelta(seconds=6))
    stop = asyncio.Event()

    with anyio.fail_after(5):
        async with asyncio.TaskGroup() as group:
            group.create_task(run_until(stop, settings))
            await appears(settings.heartbeat_file)
            stop.set()
    assert (await load(redis, settings)).phase is Phase.QUESTION_OPEN


async def test_docker_can_stop_the_program(settings: Settings) -> None:
    """SIGTERM ends it cleanly, as `docker stop` expects.

    Args:
        settings (Settings): Its Redis prefix and heartbeat file.
    """
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "workers.game_runner",
        env={
            **os.environ,
            "REDIS_PREFIX": settings.redis_prefix,
            "HEARTBEAT_FILE": str(settings.heartbeat_file),
        },
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        with anyio.fail_after(15):
            await appears(settings.heartbeat_file)
            process.send_signal(signal.SIGTERM)
            _, log = await process.communicate()
    finally:
        if process.returncode is None:
            process.kill()

    assert process.returncode == 0
    assert b"Game runner stopped" in log
