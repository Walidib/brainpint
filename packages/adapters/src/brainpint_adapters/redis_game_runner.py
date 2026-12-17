"""The game runner's alarms, on Redis.

Every game that is waiting for a timer is in one sorted set, with the
time to wake it as its score. Anything that changes a game sets its
alarm here, and the worker in `services/workers` looks for those that
are due. Nothing is kept in the worker's memory, so it can stop and
start again in the middle of a game.
"""

import math
from datetime import datetime, timedelta

from redis.asyncio import Redis

from brainpint_adapters import KEEP_FOR

# How long a worker has to wake a game it has picked up. If it hasn't
# set the next alarm by then, the game is picked up again.
PICK_UP_FOR = timedelta(seconds=5)

# The most games to pick up at a time.
MOST_AT_ONCE = 100

# KEYS: the alarms, the version that last set this one. ARGV: game ID,
# milliseconds or "" for never, version, seconds to keep the version.
_WAKE = """
local last = redis.call('GET', KEYS[2])
if last and tonumber(ARGV[3]) < tonumber(last) then
    return 0
end
redis.call('SET', KEYS[2], ARGV[3], 'EX', ARGV[4])
if ARGV[2] == '' then
    redis.call('ZREM', KEYS[1], ARGV[1])
else
    redis.call('ZADD', KEYS[1], ARGV[2], ARGV[1])
end
return 1
"""

# KEYS: the alarms. ARGV: now, when to try again, the most to take.
_PICK_UP = """
local due = redis.call('ZRANGE', KEYS[1], '-inf', ARGV[1], 'BYSCORE', 'LIMIT', 0, ARGV[3])
for _, game_id in ipairs(due) do
    redis.call('ZADD', KEYS[1], ARGV[2], game_id)
end
return due
"""


def _milliseconds(at: datetime) -> int:
    """Write a time as a score.

    Args:
        at (datetime): The time.

    Returns:
        int: Milliseconds since 1970, rounded up, because a game woken
            a moment early would only have to be woken again.
    """
    return math.ceil(at.timestamp() * 1000)


class RedisGameRunner:
    """Sets alarms for games, and finds those that are due."""

    def __init__(self, redis: Redis, *, prefix: str = "brainpint") -> None:
        """Use a Redis client that the caller opens and closes.

        Args:
            redis (Redis): An async client that answers in bytes.
            prefix (str): What every key starts with.
        """
        self._redis = redis
        self._alarms = f"{prefix}:alarms"
        self._versions = f"{prefix}:alarm-version"
        self._wake = redis.register_script(_WAKE)
        self._pick_up = redis.register_script(_PICK_UP)

    async def wake(self, game_id: str, at: datetime | None, *, version: int) -> None:
        """Set when to wake a game, in place of any time set before.

        Args:
            game_id (str): The game.
            at (datetime | None): When to wake it, or None for never.
            version (int): The version of the game that asked; older
                than the last one is ignored.
        """
        await self._wake(
            keys=[self._alarms, f"{self._versions}:{game_id}"],
            args=[
                game_id,
                "" if at is None else _milliseconds(at),
                version,
                int(KEEP_FOR.total_seconds()),
            ],
        )

    async def pick_up(self, now: datetime) -> list[str]:
        """Take the games that are due, for this worker to wake.

        Their alarms are put back by 5 seconds, not removed. Waking a
        game sets its next alarm, so that only matters if the worker
        fails first: then the game is picked up again. No two workers
        get the same game at the same time.

        Args:
            now (datetime): The time now.

        Returns:
            list[str]: The games' IDs, the longest overdue first.
        """
        again = _milliseconds(now + PICK_UP_FOR)
        due: list[bytes] = await self._pick_up(
            keys=[self._alarms], args=[int(now.timestamp() * 1000), again, MOST_AT_ONCE]
        )
        return [game_id.decode() for game_id in due]

    async def forget(self, game_id: str) -> None:
        """Drop the alarm of a game that no longer exists.

        Args:
            game_id (str): The game.
        """
        await self._redis.zrem(self._alarms, game_id)
