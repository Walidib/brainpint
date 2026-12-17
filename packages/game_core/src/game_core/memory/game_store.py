"""A game state store in a dictionary."""

from game_core.ports.game_store import CodeTakenError, StaleGameError
from game_core.state import GameState


class MemoryGameStore:
    """Keeps games in memory. States can't change, so none are copied.

    Nothing here awaits, so no other task can run halfway through a
    save. That makes the check and the save one step.
    """

    def __init__(self) -> None:
        """Start with no games."""
        self._games: dict[str, GameState] = {}
        self._codes: dict[str, str] = {}

    async def create(self, state: GameState) -> None:
        """Store a new game, and make it findable by its code.

        Args:
            state (GameState): The new game, in its lobby.

        Raises:
            CodeTakenError: If a stored game has the same code or ID.
        """
        game_id, code = state.snapshot.game_id, state.snapshot.code
        if game_id in self._games or code in self._codes:
            raise CodeTakenError(code)
        self._games[game_id] = state
        self._codes[code] = game_id

    async def load(self, game_id: str) -> GameState | None:
        """Load a game as it was last saved.

        Args:
            game_id (str): The game's ID.

        Returns:
            GameState | None: The game, or None if there isn't one.
        """
        return self._games.get(game_id)

    async def find(self, code: str) -> str | None:
        """Find the game that players join with a code.

        Args:
            code (str): The code, exactly as in the snapshot.

        Returns:
            str | None: The game's ID, or None if no game has the code.
        """
        return self._codes.get(code)

    async def save(self, state: GameState, *, replacing: int) -> None:
        """Save a game, unless someone else has saved it first.

        Args:
            state (GameState): The game to save.
            replacing (int): The version that was loaded.

        Raises:
            StaleGameError: If another version is stored, or none is.
        """
        stored = self._games.get(state.snapshot.game_id)
        if stored is None or stored.version != replacing:
            raise StaleGameError(state.snapshot.game_id)
        self._games[state.snapshot.game_id] = state
