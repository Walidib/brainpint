"""The game state store: where games live while they are played.

In memory for tests, Redis locally, DynamoDB on AWS. A real adapter
also forgets each game some time after it ends.
"""

from typing import Protocol

from game_core.state import GameState


class CodeTakenError(Exception):
    """Another game has this code (or this ID), so pick another."""


class StaleGameError(Exception):
    """The stored game isn't the one that was loaded any more."""


class GameStore(Protocol):
    """Creates, loads and saves games."""

    async def create(self, state: GameState) -> None:
        """Store a new game, and make it findable by its code.

        Args:
            state (GameState): The new game, in its lobby.

        Raises:
            CodeTakenError: If a stored game has the same code or ID.
        """

    async def load(self, game_id: str) -> GameState | None:
        """Load a game as it was last saved.

        Args:
            game_id (str): The game's ID.

        Returns:
            GameState | None: The game, or None if there isn't one.
        """

    async def find(self, code: str) -> str | None:
        """Find the game that players join with a code.

        Args:
            code (str): The code, exactly as in the snapshot.

        Returns:
            str | None: The game's ID, or None if no game has the code.
        """

    async def save(self, state: GameState, *, replacing: int) -> None:
        """Save a game, unless someone else has saved it first.

        Two phones can load the same game at the same moment. Without
        this check the second save would wipe out the first one's
        answer. The check and the save must happen as one step.

        Args:
            state (GameState): The game to save.
            replacing (int): The version that was loaded, and must
                still be the one stored.

        Raises:
            StaleGameError: If another version is stored, or none is.
                Load the game and try again.
        """
