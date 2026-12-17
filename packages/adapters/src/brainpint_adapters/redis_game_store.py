"""The game state store, on Redis.

Each game is a hash with two fields: its version, and the game as JSON.
A second key leads from its code to its ID. Both keys expire together.

Creating and saving are small Lua scripts. Redis runs a script without
letting anything else in between, which makes "check, then write" one
step even with many servers.
"""

import asyncio
import random
from typing import cast

from redis.asyncio import Redis

from brainpint_adapters import KEEP_FOR
from brainpint_adapters.codec import decode_state, encode_state
from game_core.ports import CodeTakenError, StaleGameError
from game_core.state import GameState

# The longest wait after a save that somebody else beat.
LONGEST_PAUSE_SECONDS = 0.02

# KEYS: the game, its code. ARGV: version, JSON, game ID, seconds.
_CREATE = """
if redis.call('EXISTS', KEYS[1], KEYS[2]) > 0 then
    return 0
end
redis.call('HSET', KEYS[1], 'version', ARGV[1], 'state', ARGV[2])
redis.call('EXPIRE', KEYS[1], ARGV[4])
redis.call('SET', KEYS[2], ARGV[3], 'EX', ARGV[4])
return 1
"""

# KEYS: the game, its code. ARGV: version, JSON, the version being
# replaced, seconds. A missing game has no version, so never matches.
_SAVE = """
if redis.call('HGET', KEYS[1], 'version') ~= ARGV[3] then
    return 0
end
redis.call('HSET', KEYS[1], 'version', ARGV[1], 'state', ARGV[2])
redis.call('EXPIRE', KEYS[1], ARGV[4])
redis.call('EXPIRE', KEYS[2], ARGV[4])
return 1
"""


class RedisGameStore:
    """Keeps games in Redis until a day after their last change."""

    def __init__(self, redis: Redis, *, prefix: str = "brainpint") -> None:
        """Use a Redis client that the caller opens and closes.

        Args:
            redis (Redis): An async client that answers in bytes, which
                is redis-py's default.
            prefix (str): What every key starts with, so tests can
                keep out of the way of real games.
        """
        self._redis = redis
        self._prefix = prefix
        self._create = redis.register_script(_CREATE)
        self._save = redis.register_script(_SAVE)
        self._seconds = int(KEEP_FOR.total_seconds())

    def _game_key(self, game_id: str) -> str:
        """Name the key that holds a game.

        Args:
            game_id (str): The game's ID.

        Returns:
            str: For example "brainpint:game:1f0c".
        """
        return f"{self._prefix}:game:{game_id}"

    def _code_key(self, code: str) -> str:
        """Name the key that leads from a code to its game.

        Args:
            code (str): The code.

        Returns:
            str: For example "brainpint:code:BX4TK".
        """
        return f"{self._prefix}:code:{code}"

    async def create(self, state: GameState) -> None:
        """Store a new game, and make it findable by its code.

        Args:
            state (GameState): The new game, in its lobby.

        Raises:
            CodeTakenError: If a stored game has the same code or ID.
        """
        snapshot = state.snapshot
        created = await self._create(
            keys=[self._game_key(snapshot.game_id), self._code_key(snapshot.code)],
            args=[state.version, encode_state(state), snapshot.game_id, self._seconds],
        )
        if not created:
            raise CodeTakenError(snapshot.code)

    async def load(self, game_id: str) -> GameState | None:
        """Load a game as it was last saved.

        Args:
            game_id (str): The game's ID.

        Returns:
            GameState | None: The game, or None if there isn't one, or
                it has expired.
        """
        data = await self._redis.hget(self._game_key(game_id), "state")
        return None if data is None else decode_state(data)

    async def find(self, code: str) -> str | None:
        """Find the game that players join with a code.

        Args:
            code (str): The code, exactly as in the snapshot.

        Returns:
            str | None: The game's ID, or None if no game has the code.
        """
        game_id = await self._redis.get(self._code_key(code))
        # A client made the default way always answers in bytes.
        return None if game_id is None else cast(bytes, game_id).decode()

    async def save(self, state: GameState, *, replacing: int) -> None:
        """Save a game, unless someone else has saved it first.

        If someone has, it waits for a random moment before saying so,
        as the caller is about to try again. Without that, two servers
        can fall into step, and the same one loses every time.

        Args:
            state (GameState): The game to save.
            replacing (int): The version that was loaded.

        Raises:
            StaleGameError: If another version is stored, or none is.
        """
        snapshot = state.snapshot
        saved = await self._save(
            keys=[self._game_key(snapshot.game_id), self._code_key(snapshot.code)],
            args=[state.version, encode_state(state), replacing, self._seconds],
        )
        if not saved:
            await asyncio.sleep(random.uniform(0, LONGEST_PAUSE_SECONDS))  # noqa: S311
            raise StaleGameError(snapshot.game_id)
