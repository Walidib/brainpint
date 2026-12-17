"""The broadcaster: tells screens that a game has changed.

It does nothing while screens poll (ADR 0003). With WebSockets it will
be Redis pub/sub locally and API Gateway on AWS.
"""

from typing import Protocol


class Broadcaster(Protocol):
    """Tells every screen showing a game to look again."""

    async def changed(self, game_id: str, *, version: int) -> None:
        """Say that a game has changed, but not how.

        Screens must not be sent the state itself, as it has the
        answers in it. They are sent a view, from `game_core.views`.

        Args:
            game_id (str): The game.
            version (int): Its new version, so a screen that already
                has it, or a later one, can ignore this.
        """
