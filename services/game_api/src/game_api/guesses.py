"""A limit on guessing game codes.

Only codes that don't exist are counted. Everyone in a pub usually
shares one internet address, so counting every join would turn real
players away.
"""

from redis.asyncio import Redis

# How many wrong codes one address may try in a minute. At this rate,
# with 100 games being played, it takes about 18 hours to find one.
MAX_WRONG_CODES = 30
WINDOW_SECONDS = 60


class GuessLimit:
    """Counts wrong codes by address, in Redis, for a minute."""

    def __init__(self, redis: Redis, *, prefix: str) -> None:
        """Use the app's Redis, so that every copy of it shares counts.

        Args:
            redis (Redis): An open client.
            prefix (str): What every key starts with.
        """
        self._redis = redis
        self._prefix = prefix

    def _key(self, address: str) -> str:
        """Name the key that holds an address's count.

        Args:
            address (str): The internet address.

        Returns:
            str: For example "brainpint:wrong-codes:203.0.113.7".
        """
        return f"{self._prefix}:wrong-codes:{address}"

    async def wait(self, address: str) -> int:
        """Say how long an address must wait to try a code.

        Args:
            address (str): The internet address.

        Returns:
            int: The seconds to wait, or 0 to go ahead.
        """
        count = await self._redis.get(self._key(address))
        if count is None or int(count) < MAX_WRONG_CODES:
            return 0
        return max(1, await self._redis.ttl(self._key(address)))

    async def record(self, address: str) -> None:
        """Count a wrong code.

        Args:
            address (str): The internet address that tried it.
        """
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.incr(self._key(address))
            # Only the first one starts the minute, so it always ends.
            pipeline.expire(self._key(address), WINDOW_SECONDS, nx=True)
            await pipeline.execute()
