"""Taking turns to change a game.

When a question opens, a whole room answers within a few seconds. Each
answer loads the game, changes it and saves it, and a save fails if
somebody else's came first. Left alone, 100 answers at once would
mostly be spent failing and trying again.

So each copy of the game API changes a game once at a time. The store's
version check is still what keeps games right, as other copies are
changing them too.
"""

import asyncio
from weakref import WeakValueDictionary


class Turns:
    """One lock for each game being changed."""

    def __init__(self) -> None:
        """Start with no locks."""
        # A lock that nobody is using or waiting for is forgotten.
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    def at(self, game_id: str) -> asyncio.Lock:
        """Find the lock for a game.

        Args:
            game_id (str): The game.

        Returns:
            asyncio.Lock: The same one for everyone changing that game.
        """
        return self._locks.setdefault(game_id, asyncio.Lock())
