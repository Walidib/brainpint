"""Fixtures for the game API's tests.

The app runs inside the test, on a real Redis, with a clock that the
test moves. `stage` plays the parts the game API doesn't: opening a
game, starting it and waking it up.
"""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import FastAPI
from game_stage import Stage
from httpx import ASGITransport, AsyncClient

from game_api.dependencies import get_now
from game_api.main import create_app
from game_api.settings import Settings
from game_core.memory import FakeClock


@pytest.fixture
def anyio_backend() -> str:
    """Run the async tests and fixtures on asyncio.

    Returns:
        str: The name anyio knows it by.
    """
    return "asyncio"


@pytest.fixture
def clock() -> FakeClock:
    """Stop the clock at the real time now, as tokens use real time.

    Returns:
        FakeClock: A clock that stands still until it is moved.
    """
    return FakeClock(datetime.now(UTC))


@pytest.fixture
def settings() -> Settings:
    """Keep the test's games apart from real ones.

    Returns:
        Settings: The usual ones, with a key prefix of its own. They
            wait longer for Redis, as Docker can stall for seconds on
            a busy laptop, and that isn't what these tests are about.
    """
    return Settings(redis_prefix=f"test-{uuid4().hex}", redis_timeout_seconds=30)


@pytest.fixture
async def app(settings: Settings, clock: FakeClock) -> AsyncIterator[FastAPI]:
    """Start the app, and delete what it stored afterwards.

    Args:
        settings (Settings): The test's settings.
        clock (FakeClock): The clock to go by.

    Yields:
        FastAPI: The running app.
    """
    app = create_app(settings)
    app.dependency_overrides[get_now] = clock.now
    async with app.router.lifespan_context(app):
        yield app
        async for key in app.state.redis.scan_iter(f"{settings.redis_prefix}:*"):
            await app.state.redis.delete(key)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Open a phone's connection to the app.

    Args:
        app (FastAPI): The running app.

    Yields:
        AsyncClient: The client. It calls the app directly, with no
            network.
    """
    async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
        yield client


@pytest.fixture
def stage(client: AsyncClient, app: FastAPI, settings: Settings, clock: FakeClock) -> Stage:
    """Set up everything a game needs besides phones.

    Args:
        client (AsyncClient): The phones' connection.
        app (FastAPI): The running app.
        settings (Settings): Has the key prefix.
        clock (FakeClock): The test's clock.

    Returns:
        Stage: The stage, with no game open yet.
    """
    return Stage(client, app.state.redis, settings.redis_prefix, clock)
