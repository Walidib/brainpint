"""The event bus: how the rest of brainpint hears about a game.

In memory for tests, Kafka locally, EventBridge and SQS on AWS. Only
publishing is part of the port: how a consumer receives events differs
too much between a Kafka consumer group and a Lambda fed by SQS.
"""

from collections.abc import Sequence
from typing import Protocol

from game_core.events import GameEvent


class EventBus(Protocol):
    """Publishes events."""

    async def publish(self, events: Sequence[GameEvent]) -> None:
        """Publish events, keeping each game's events in order.

        An event may be delivered more than once. Consumers use its
        `key` to ignore one they have already handled.

        Args:
            events (Sequence[GameEvent]): What happened, in order. May
                be empty.
        """
