"""The game runner: wakes each game when its time is up.

Run it with:
    uv run python -m workers.game_runner

It decides nothing about the game. It looks at the alarms in Redis four
times a second and tells each game that is due what the time is; the
game core does the rest.
"""

import asyncio
import contextlib
import logging
import signal
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from redis.asyncio import Redis
from redis.exceptions import RedisError

from brainpint_adapters.redis_game_runner import RedisGameRunner
from brainpint_adapters.redis_games import redis_games
from game_core.service import GameNotFoundError, GameService
from workers.settings import Settings

logger = logging.getLogger(__name__)

# How long to wait between looks. Phones poll every second or two, so
# nobody can notice a quarter of a second.
LOOK_EVERY_SECONDS = 0.25


class GameWaker:
    """Looks for games that are due, and wakes them."""

    def __init__(self, *, games: GameService, alarms: RedisGameRunner) -> None:
        """Choose what to work with.

        Args:
            games (GameService): Changes games by the rules.
            alarms (RedisGameRunner): Knows which games are due.
        """
        self._games = games
        self._alarms = alarms

    async def wake_due(self, now: datetime) -> None:
        """Wake every game that is due, all at the same time.

        Args:
            now (datetime): The time now.

        Raises:
            RedisError: If Redis can't say what is due.
        """
        due = await self._alarms.pick_up(now)
        await asyncio.gather(*(self._wake(game_id, now) for game_id in due))

    async def _wake(self, game_id: str, now: datetime) -> None:
        """Wake one game, whatever happens.

        One broken game mustn't stop the others. It is picked up again
        in a few seconds, as its alarm was put back, not removed.

        Args:
            game_id (str): The game.
            now (datetime): The time now.
        """
        try:
            await self._games.wake(game_id, now)
        except GameNotFoundError:
            await self._forget(game_id)
        except Exception as error:
            # Only the kind of error: its text may hold nicknames.
            logger.error("Game %s couldn't be woken: %s", game_id, type(error).__name__)

    async def _forget(self, game_id: str) -> None:
        """Drop the alarm of a game that has gone, if Redis is there.

        Args:
            game_id (str): The game.
        """
        # If this fails, the game is picked up and dropped next time.
        with contextlib.suppress(RedisError):
            await self._alarms.forget(game_id)

    async def run(
        self,
        stop: asyncio.Event,
        *,
        now: Callable[[], datetime],
        pause: Callable[[], Awaitable[None]],
        beat: Callable[[], None],
    ) -> None:
        """Keep looking until told to stop.

        It stops between looks, so a game is never left half woken.

        Args:
            stop (asyncio.Event): Set to finish.
            now (Callable[[], datetime]): Reads the clock.
            pause (Callable[[], Awaitable[None]]): Waits between looks.
            beat (Callable[[], None]): Called after each look that
                worked, to show that the worker is alive and well.
        """
        reachable = True
        while not stop.is_set():
            try:
                await self.wake_due(now())
            except RedisError as error:
                if reachable:
                    logger.error("Redis can't be reached: %s", type(error).__name__)
                reachable = False
            else:
                if not reachable:
                    logger.info("Redis can be reached again")
                reachable = True
                beat()
            await pause()


async def run_until(stop: asyncio.Event, settings: Settings) -> None:
    """Run the game runner on real time, until told to stop.

    Args:
        stop (asyncio.Event): Set to finish.
        settings (Settings): Where Redis is.
    """

    async def pause() -> None:
        """Wait a moment, or less if it's time to stop."""
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), LOOK_EVERY_SECONDS)

    redis = Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=settings.redis_timeout_seconds,
        socket_timeout=settings.redis_timeout_seconds,
    )
    try:
        waker = GameWaker(
            games=redis_games(redis, prefix=settings.redis_prefix),
            alarms=RedisGameRunner(redis, prefix=settings.redis_prefix),
        )
        logger.info("Game runner started")
        await waker.run(
            stop, now=lambda: datetime.now(UTC), pause=pause, beat=settings.heartbeat_file.touch
        )
        logger.info("Game runner stopped")
    finally:
        await redis.aclose()


async def main() -> None:
    """Run until Docker, Kubernetes or Ctrl+C asks it to stop."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    stop = asyncio.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(name, stop.set)
    await run_until(stop, Settings())


if __name__ == "__main__":
    asyncio.run(main())
