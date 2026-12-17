"""Run the results worker, which saves how games ended.

Run it with:
    uv run services/platform/manage.py record_results
"""

import logging
import signal
import socket
import time
from pathlib import Path
from types import FrameType
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser
from django.utils import timezone
from redis import Redis

from brainpint_platform.games.recorder import Recorder, run

# How long to wait before trying again when Redis or the database is
# out of reach.
TROUBLE_PAUSE_SECONDS = 2

# Touched after each read, for Docker's health check. A worker that
# hasn't touched it for 30 seconds is stuck, or can't reach Redis or
# the database.
HEARTBEAT = Path("/tmp/brainpint-results-alive")  # noqa: S108 (only a timestamp)


class Command(BaseCommand):
    """Save each game's results as it ends, until stopped.

    Attributes:
        help (str): The description `manage.py help` shows.
    """

    help = "Save how games end, from the event stream, until stopped."

    def add_arguments(self, parser: CommandParser) -> None:
        """Add the command's options.

        Args:
            parser (CommandParser): The command's argument parser.
        """
        parser.add_argument(
            "--once", action="store_true", help="Handle what is waiting, then stop."
        )

    def handle(self, *args: Any, **options: Any) -> None:
        """Read and save until Docker, Kubernetes or Ctrl+C says stop.

        Args:
            *args (Any): Unused positional arguments.
            **options (Any): The parsed options; `once` is used.
        """
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        stopping = False

        def stop(number: int, frame: FrameType | None) -> None:
            """Finish the batch being saved, then stop.

            Args:
                number (int): The signal.
                frame (FrameType | None): Where the program was.
            """
            nonlocal stopping
            stopping = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        steps = 0

        def going() -> bool:
            """Say whether to read again.

            Returns:
                bool: False once told to stop, or after one read with
                    `--once`.
            """
            nonlocal steps
            steps += 1
            return not stopping and not (options["once"] and steps > 1)

        # The socket waits longer than a read does.
        with Redis.from_url(
            settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=10
        ) as redis:
            recorder = Recorder(
                redis,
                prefix=settings.REDIS_PREFIX,
                name=socket.gethostname(),
                wait_ms=0 if options["once"] else 5000,
            )
            run(
                recorder,
                going=going,
                now=timezone.now,
                beat=HEARTBEAT.touch,
                pause=lambda: time.sleep(TROUBLE_PAUSE_SECONDS),
            )
