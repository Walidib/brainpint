"""Fixtures for the workers' tests: a real Redis and a fake clock."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import pytest
from redis.asyncio import Redis

from brainpint_adapters.redis_game_runner import RedisGameRunner
from brainpint_adapters.redis_games import redis_games
from game_core.service import GameService
from workers.game_runner import GameWaker
from workers.settings import Settings


@pytest.fixture
def anyio_backend() -> str:
    """Run the async tests and fixtures on asyncio.

    Returns:
        str: The name anyio knows it by.
    """
    return "asyncio"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Keep the test's games and files apart from real ones.

    Args:
        tmp_path (Path): pytest's temporary folder for this test.

    Returns:
        Settings: The usual ones, with their own prefix and heartbeat.
    """
    return Settings(redis_prefix=f"test-{uuid4().hex}", heartbeat_file=tmp_path / "heartbeat")


@pytest.fixture
async def redis(settings: Settings) -> AsyncIterator[Redis]:
    """Connect to Redis, and tidy up afterwards.

    Args:
        settings (Settings): The test's settings.

    Yields:
        Redis: An open client.
    """
    client = Redis.from_url(settings.redis_url)
    try:
        yield client
        async for key in client.scan_iter(f"{settings.redis_prefix}:*"):
            await client.delete(key)
    finally:
        await client.aclose()


@pytest.fixture
def games(redis: Redis, settings: Settings) -> GameService:
    """Give the service that Django and the game API also use.

    Args:
        redis (Redis): An open client.
        settings (Settings): Has the key prefix.

    Returns:
        GameService: The service.
    """
    return redis_games(redis, prefix=settings.redis_prefix)


@pytest.fixture
def waker(redis: Redis, settings: Settings, games: GameService) -> GameWaker:
    """Give the worker to test.

    Args:
        redis (Redis): An open client.
        settings (Settings): Has the key prefix.
        games (GameService): Changes games.

    Returns:
        GameWaker: The worker.
    """
    return GameWaker(games=games, alarms=RedisGameRunner(redis, prefix=settings.redis_prefix))
