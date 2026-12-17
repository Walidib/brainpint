"""Where Django meets the games being played, in Redis.

Django's views are ordinary functions and the adapters are async, so
this is the one place that crosses over. A Redis client belongs to the
event loop it was opened in, and each call here gets a new loop, so
each opens a client of its own. Hosts open few games, so that's cheap.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

from asgiref.sync import async_to_sync
from django.conf import settings
from redis.asyncio import Redis

from brainpint_adapters.redis_event_bus import RedisEventBus
from brainpint_adapters.redis_game_store import RedisGameStore
from brainpint_adapters.redis_games import redis_games
from game_core.inputs import GameInput
from game_core.rules import Outcome
from game_core.service import create_game
from game_core.snapshot import GameSnapshot
from game_core.state import GameState


@asynccontextmanager
async def _connect() -> AsyncIterator[Redis]:
    """Open a Redis client, and close it afterwards.

    Yields:
        Redis: The client. It gives up after 2 seconds, so a page never
            hangs when Redis is down.
    """
    client = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
    try:
        yield client
    finally:
        await client.aclose()


@async_to_sync
async def create(snapshot: GameSnapshot, at: datetime) -> None:
    """Store a new game and announce it.

    Args:
        snapshot (GameSnapshot): The quiz and its settings.
        at (datetime): The time now.

    Raises:
        CodeTakenError: If another game has the code.
        RedisError: If Redis can't be reached.
    """
    async with _connect() as redis:
        await create_game(
            snapshot,
            at,
            store=RedisGameStore(redis, prefix=settings.REDIS_PREFIX),
            bus=RedisEventBus(redis, prefix=settings.REDIS_PREFIX),
        )


@async_to_sync
async def load(game_id: str) -> GameState | None:
    """Load a game as it is now.

    Args:
        game_id (str): The game's ID.

    Returns:
        GameState | None: The game, or None once it has expired.

    Raises:
        RedisError: If Redis can't be reached.
    """
    async with _connect() as redis:
        return await RedisGameStore(redis, prefix=settings.REDIS_PREFIX).load(game_id)


@async_to_sync
async def apply(game_id: str, game_input: GameInput) -> Outcome:
    """Give a game an input from its host.

    Args:
        game_id (str): The game's ID.
        game_input (GameInput): What the host did, and when.

    Returns:
        Outcome: The game now, or the reason it was refused.

    Raises:
        GameNotFoundError: If the game has expired.
        StaleGameError: If the game kept changing on every attempt.
        RedisError: If Redis can't be reached.
    """
    async with _connect() as redis:
        return await redis_games(redis, prefix=settings.REDIS_PREFIX).apply(game_id, game_input)
