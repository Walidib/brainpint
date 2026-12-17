"""A game runner whose clock only moves when a test moves it."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

# What to do when a game's time is up: `GameService.wake` in real use.
type WakeHandler = Callable[[str, datetime], Awaitable[None]]


class FakeClock:
    """A clock that stands still until it is moved."""

    def __init__(self, start: datetime) -> None:
        """Set the clock.

        Args:
            start (datetime): The time to show, with a time zone.
        """
        self._now = start

    def now(self) -> datetime:
        """Read the clock.

        Returns:
            datetime: The time it shows.
        """
        return self._now

    def move_to(self, when: datetime) -> None:
        """Move the clock forwards.

        Args:
            when (datetime): The time to show. An earlier time than now
                is ignored, as a clock never goes back.
        """
        self._now = max(self._now, when)


@dataclass(frozen=True, slots=True)
class _Alarm:
    """When a game asked to be woken.

    Attributes:
        at (datetime | None): The time, or None for never.
        version (int): The version of the game that asked.
    """

    at: datetime | None
    version: int


class FakeRunner:
    """Wakes games in order as a fake clock is moved, without waiting.

    Attributes:
        clock (FakeClock): The clock it goes by.
    """

    def __init__(self, clock: FakeClock) -> None:
        """Start with no alarms set.

        Args:
            clock (FakeClock): The clock to go by.
        """
        self.clock = clock
        self._alarms: dict[str, _Alarm] = {}

    async def wake(self, game_id: str, at: datetime | None, *, version: int) -> None:
        """Set when to wake a game, in place of any time set before.

        Args:
            game_id (str): The game.
            at (datetime | None): When to wake it, or None for never.
            version (int): The version of the game that asked; older
                than the last one is ignored.
        """
        last = self._alarms.get(game_id)
        if last is None or version >= last.version:
            self._alarms[game_id] = _Alarm(at, version)

    def alarm(self, game_id: str) -> datetime | None:
        """Say when a game will be woken.

        Args:
            game_id (str): The game.

        Returns:
            datetime | None: The time, or None if it is left asleep.
        """
        alarm = self._alarms.get(game_id)
        return alarm.at if alarm else None

    async def run_until(self, when: datetime, handler: WakeHandler) -> None:
        """Move the clock, waking each game as its time comes.

        A game that asks to be woken again before `when` will be.

        Args:
            when (datetime): The time to stop at.
            handler (WakeHandler): Called with the game's ID and the
                time, for each game that is due.
        """
        while due := [
            (alarm.at, game_id)
            for game_id, alarm in self._alarms.items()
            if alarm.at is not None and alarm.at <= when
        ]:
            at, game_id = min(due)
            self._alarms[game_id] = _Alarm(None, self._alarms[game_id].version)
            self.clock.move_to(at)
            await handler(game_id, self.clock.now())
        self.clock.move_to(when)
