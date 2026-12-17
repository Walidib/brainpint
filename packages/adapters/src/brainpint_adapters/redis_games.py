"""The game service with every port on Redis, as the services use it."""

from redis.asyncio import Redis

from brainpint_adapters.redis_event_bus import RedisEventBus
from brainpint_adapters.redis_game_runner import RedisGameRunner
from brainpint_adapters.redis_game_store import RedisGameStore
from game_core.memory import NoBroadcaster
from game_core.service import GameService


def redis_games(redis: Redis, *, prefix: str = "brainpint") -> GameService:
    """Join the game core to Redis.

    Django, the game API and the game runner must all use the same
    adapters, or a change made by one would be missed by the others.

    Args:
        redis (Redis): An open async client.
        prefix (str): What every key starts with.

    Returns:
        GameService: The service. Screens poll, so it tells nobody when
            a game changes.
    """
    return GameService(
        store=RedisGameStore(redis, prefix=prefix),
        bus=RedisEventBus(redis, prefix=prefix),
        runner=RedisGameRunner(redis, prefix=prefix),
        broadcaster=NoBroadcaster(),
    )
