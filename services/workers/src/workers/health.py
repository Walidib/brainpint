"""The game runner's health check, for Docker and Kubernetes.

The worker has no web server to ask, so it touches a file after each
look for work. If the file is old, the worker is stuck or can't reach
Redis. Run it with:
    python -m workers.health
"""

import sys
import time

from workers.settings import Settings

# The worker looks four times a second, and waits 2 seconds for Redis.
OLDEST_SECONDS = 10


def is_healthy(settings: Settings, now: float) -> bool:
    """Say whether the worker has looked for work lately.

    Args:
        settings (Settings): Where the file is.
        now (float): The time now, in seconds since 1970.

    Returns:
        bool: False if it hasn't, or if it never has.
    """
    try:
        return now - settings.heartbeat_file.stat().st_mtime <= OLDEST_SECONDS
    except FileNotFoundError:
        return False


if __name__ == "__main__":
    sys.exit(0 if is_healthy(Settings(), time.time()) else 1)
