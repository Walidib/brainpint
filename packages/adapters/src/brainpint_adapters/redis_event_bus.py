"""The event bus, on a Redis stream.

A stream keeps its events, so a consumer that was busy or restarting
can catch up, which Redis's publish/subscribe can't do. Kafka takes
over this job in BP-041.
"""

from collections.abc import Sequence
from datetime import UTC, datetime

from redis.asyncio import Redis

from brainpint_adapters import KEEP_FOR
from brainpint_adapters.codec import encode_event
from game_core.events import GameEvent

# The stream's one field, which holds the event as JSON.
EVENT_FIELD = b"event"


class RedisEventBus:
    """Adds events to the end of one stream, shared by every game.

    Attributes:
        stream (str): The stream's key.
    """

    def __init__(self, redis: Redis, *, prefix: str = "brainpint") -> None:
        """Use a Redis client that the caller opens and closes.

        Args:
            redis (Redis): An async client.
            prefix (str): What the stream's key starts with, so tests
                can keep out of the way of real events.
        """
        self._redis = redis
        self.stream = f"{prefix}:events"

    async def publish(self, events: Sequence[GameEvent]) -> None:
        """Publish events, keeping each game's events in order.

        They are added together or not at all. Events more than a day
        old are removed at the same time, and the whole stream goes
        when nothing has been published for a day.

        Args:
            events (Sequence[GameEvent]): What happened, in order. May
                be empty.
        """
        if not events:
            return
        oldest = int((datetime.now(UTC) - KEEP_FOR).timestamp() * 1000)
        async with self._redis.pipeline(transaction=True) as pipeline:
            for event in events:
                pipeline.xadd(
                    self.stream,
                    {EVENT_FIELD: encode_event(event)},
                    minid=oldest,
                    approximate=False,
                )
            pipeline.expire(self.stream, KEEP_FOR)
            await pipeline.execute()
