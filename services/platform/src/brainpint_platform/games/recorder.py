"""The results worker: reads game events and saves how games ended.

Every service publishes to one Redis stream. This reads it as a
consumer group, so each event is handled once even with several
workers, and an event is only confirmed once its results are saved. If
the worker stops halfway, the event is picked up again. Kafka takes
over in BP-041.
"""

import logging
from collections.abc import Callable
from datetime import datetime
from typing import cast

from django.db import DatabaseError, close_old_connections
from redis import Redis
from redis.exceptions import RedisError, ResponseError

from brainpint_adapters.codec import decode_event
from brainpint_adapters.redis_event_bus import EVENT_FIELD
from brainpint_platform.games import results

logger = logging.getLogger(__name__)

# The group's name. Another consumer, such as a league table, would
# have its own group, and get every event as well.
GROUP = "platform-results"

# How many events to take at a time.
BATCH = 50

# An event handed to a worker that hasn't confirmed it after this long
# is given to another, or to the same one after a restart.
STUCK_MS = 60_000

# How often to delete old leaderboards.
FORGET_EVERY_SECONDS = 24 * 60 * 60

type Entry = tuple[bytes, dict[bytes, bytes]]


class Recorder:
    """Reads the event stream and saves results.

    Attributes:
        stream (str): The stream's key.
    """

    def __init__(self, redis: Redis, *, prefix: str, name: str, wait_ms: int = 5000) -> None:
        """Choose the stream and say who is reading it.

        Args:
            redis (Redis): A client, whose socket timeout is longer
                than `wait_ms`.
            prefix (str): What the stream's key starts with.
            name (str): This worker's name in the group, such as its
                host name. Use the same one after a restart.
            wait_ms (int): How long to wait for new events.
        """
        self._redis = redis
        self._name = name
        self._wait_ms = wait_ms
        self.stream = f"{prefix}:events"

    def join(self) -> None:
        """Join the group, making it and the stream if they are missing.

        A new group starts from the oldest event kept, so games that
        ended before the worker started are saved as well.
        """
        try:
            self._redis.xgroup_create(self.stream, GROUP, id="0", mkstream=True)
        except ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise

    def step(self) -> int:
        """Handle the events waiting, or wait a moment for some.

        Events left by a worker that stopped come first.

        Returns:
            int: How many events were handled.

        Raises:
            RedisError: If Redis can't be reached.
        """
        try:
            entries = self._stuck() or self._new()
        except ResponseError as error:
            # A stream expires after a quiet day, and its group with it.
            if "NOGROUP" not in str(error):
                raise
            logger.info("Joining the group again, as the stream had gone")
            self.join()
            return 0
        if entries:
            # Like a web request: drop a connection that has gone bad.
            close_old_connections()
        for entry_id, fields in entries:
            self._handle(entry_id, fields)
        return len(entries)

    def _stuck(self) -> list[Entry]:
        """Take over events that another worker hasn't confirmed.

        Returns:
            list[Entry]: The events, oldest first.
        """
        answer = self._redis.xautoclaim(
            self.stream, GROUP, self._name, min_idle_time=STUCK_MS, start_id="0-0", count=BATCH
        )
        # An event deleted for age meanwhile is left out by Redis, and
        # dropped from the pending list.
        return cast(list[Entry], answer[1])

    def _new(self) -> list[Entry]:
        """Wait for events nobody has been given yet.

        Returns:
            list[Entry]: The events, oldest first.
        """
        answer = self._redis.xreadgroup(
            GROUP, self._name, {self.stream: ">"}, count=BATCH, block=self._wait_ms
        )
        if not answer:
            return []
        # The reply is one [stream, events] pair for each stream.
        streams = cast(list[tuple[bytes, list[Entry]]], answer)
        return streams[0][1]

    def _handle(self, entry_id: bytes, fields: dict[bytes, bytes]) -> None:
        """Save one event's results, then confirm it.

        An event that can't be read is confirmed anyway, or it would
        come back for ever. One that can't be saved is left, to be
        tried again in a minute.

        Args:
            entry_id (bytes): The event's ID in the stream.
            fields (dict[bytes, bytes]): The event.
        """
        try:
            event = decode_event(fields[EVENT_FIELD])
        except KeyError, ValueError, TypeError:
            logger.error("Event %s can't be read, so it is skipped", entry_id.decode())
        else:
            try:
                if results.record(event):
                    logger.info("Saved how game %s ended", event.game_id)
            except Exception as error:
                # Only the kind of error: its text may hold nicknames.
                logger.error("Game %s couldn't be saved: %s", event.game_id, type(error).__name__)
                return
        self._redis.xack(self.stream, GROUP, entry_id)


def run(
    recorder: Recorder,
    *,
    going: Callable[[], bool],
    now: Callable[[], datetime],
    beat: Callable[[], None],
    pause: Callable[[], None],
) -> None:
    """Read until told to stop, and forget old leaderboards daily.

    If Redis or the database can't be reached, or the database hasn't
    been migrated yet, it says so once and keeps trying. Nothing is
    lost meanwhile: the events wait in the stream.

    Args:
        recorder (Recorder): Reads and saves.
        going (Callable[[], bool]): Says whether to carry on.
        now (Callable[[], datetime]): Reads the clock.
        beat (Callable[[], None]): Called after each read that worked,
            to show that the worker is alive and well.
        pause (Callable[[], None]): Waits a moment before trying
            again after trouble.
    """
    joined = False
    forgot_at: datetime | None = None
    trouble: str | None = None
    while going():
        try:
            if not joined:
                recorder.join()
                joined = True
            if forgot_at is None or (now() - forgot_at).total_seconds() >= FORGET_EVERY_SECONDS:
                at = now()
                close_old_connections()
                logger.info("Forgot %s old leaderboard rows", results.forget_old_leaderboards(at))
                forgot_at = at
            recorder.step()
        except (RedisError, DatabaseError) as error:
            # Only the kind of error: its text may hold nicknames.
            if trouble is None:
                logger.error("Results can't be saved just now: %s", type(error).__name__)
            trouble = type(error).__name__
            close_old_connections()
            pause()
            continue
        if trouble is not None:
            logger.info("Results can be saved again")
            trouble = None
        beat()
