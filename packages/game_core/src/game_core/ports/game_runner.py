"""The game runner: what wakes a game when its time is up.

A fake clock for tests, an asyncio task locally, Step Functions on AWS.
"""

from datetime import datetime
from typing import Protocol


class GameRunner(Protocol):
    """Sends each game a tick at the time it asked for."""

    async def wake(self, game_id: str, at: datetime | None, *, version: int) -> None:
        """Set when to wake a game, in place of any time set before.

        Two changes to a game can arrive here in the wrong order, so a
        call for an older version than the last one is ignored. If it
        weren't, a question could close late.

        Args:
            game_id (str): The game.
            at (datetime | None): When to wake it; at once if that has
                passed. None to leave it asleep.
            version (int): The version of the game that asked.
        """
