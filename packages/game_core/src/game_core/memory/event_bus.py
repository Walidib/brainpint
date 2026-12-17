"""An event bus that delivers at once, in the same process."""

from collections.abc import Awaitable, Callable, Sequence

from game_core.events import GameEvent

type EventHandler = Callable[[GameEvent], Awaitable[None]]


class MemoryEventBus:
    """Hands each event to every subscriber, and remembers it.

    Attributes:
        published (list[GameEvent]): Everything published, in order.
    """

    def __init__(self) -> None:
        """Start with no events and no subscribers."""
        self.published: list[GameEvent] = []
        self._handlers: list[EventHandler] = []

    def subscribe(self, handler: EventHandler) -> None:
        """Call a function with every event from now on.

        Args:
            handler (EventHandler): An async function that takes one
                event.
        """
        self._handlers.append(handler)

    async def publish(self, events: Sequence[GameEvent]) -> None:
        """Publish events, keeping each game's events in order.

        Args:
            events (Sequence[GameEvent]): What happened, in order.
        """
        for event in events:
            self.published.append(event)
            for handler in self._handlers:
                await handler(event)
