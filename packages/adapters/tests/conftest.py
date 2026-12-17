"""Fixtures for the Redis adapters' tests.

They need a real Redis: Docker Compose locally, a service in CI.
"""

import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from game_strategies import playable_snapshot
from redis.asyncio import Redis

from game_core.snapshot import GameSnapshot


@pytest.fixture
def snapshot() -> GameSnapshot:
    """Build the game core's small test game.

    Returns:
        GameSnapshot: A timed game of three questions.
    """
    return playable_snapshot()


@pytest.fixture
def anyio_backend() -> str:
    """Run the async tests and fixtures on asyncio.

    Returns:
        str: The name anyio knows it by.
    """
    return "asyncio"


@pytest.fixture
def prefix() -> str:
    """Choose a key prefix nothing else uses.

    Returns:
        str: A new one for each test, so real games aren't touched.
    """
    return f"test-{uuid4().hex}"


@pytest.fixture
async def redis(prefix: str) -> AsyncIterator[Redis]:
    """Connect to Redis, and tidy up afterwards.

    Args:
        prefix (str): The test's own key prefix.

    Yields:
        Redis: An open client.
    """
    client = Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6380/0"))
    try:
        yield client
        async for key in client.scan_iter(f"{prefix}:*"):
            await client.delete(key)
    finally:
        await client.aclose()
