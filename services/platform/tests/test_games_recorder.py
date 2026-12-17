"""Tests for the results worker, against a real Redis and PostgreSQL."""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from django.core.management import call_command
from django.db import DatabaseError
from django.utils import timezone
from pytest_django import Settings
from redis import Redis
from redis.exceptions import RedisError

from brainpint_adapters.codec import encode_event
from brainpint_adapters.redis_event_bus import EVENT_FIELD
from brainpint_platform.accounts.models import User
from brainpint_platform.games import recorder, results
from brainpint_platform.games.models import Game, Standing
from game_core.events import FinalStanding, GameCancelled, GameEvent, GameFinished, PlayerJoined

pytestmark = pytest.mark.django_db

type Publish = Callable[[GameEvent], None]


@pytest.fixture(autouse=True)
def keep_connection(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the test's database connection open.

    The worker closes old connections, as Django does after each web
    request; in a test that would close the one holding the test's
    transaction. Django's own test cases turn it off the same way.

    Args:
        monkeypatch (pytest.MonkeyPatch): Undoes it after the test.
    """
    monkeypatch.setattr(recorder, "close_old_connections", lambda: None)


@pytest.fixture
def game(host: User) -> Game:
    """Make a game the host opened, which hasn't ended.

    Args:
        host (User): The Red Lion's owner.

    Returns:
        Game: "Friday quiz", code "BX4TK".
    """
    assert host.organisation is not None
    return Game.objects.create(organisation=host.organisation, title="Friday quiz", code="BX4TK")


@pytest.fixture
def publish(redis: Redis, settings: Settings) -> Publish:
    """Add events to the test's stream, as the game services do.

    Args:
        redis (Redis): A client for the test's corner of Redis.
        settings (Settings): Where that corner is.

    Returns:
        Publish: Adds one event.
    """

    def add(event: GameEvent) -> None:
        """Add an event to the end of the stream.

        Args:
            event (GameEvent): The event.
        """
        redis.xadd(f"{settings.REDIS_PREFIX}:events", {EVENT_FIELD: encode_event(event)})

    return add


@pytest.fixture
def reader(redis: Redis, settings: Settings) -> recorder.Recorder:
    """Make a worker that has joined the group, and doesn't wait.

    Args:
        redis (Redis): A client for the test's corner of Redis.
        settings (Settings): Where that corner is.

    Returns:
        recorder.Recorder: The worker, called "one".
    """
    worker = recorder.Recorder(redis, prefix=settings.REDIS_PREFIX, name="one", wait_ms=10)
    worker.join()
    return worker


def won(game: Game) -> GameFinished:
    """Build the event for a game Zoë won with 7 points.

    Args:
        game (Game): The game.

    Returns:
        GameFinished: The event.
    """
    return GameFinished(
        game_id=str(game.pk),
        seq=9,
        at=timezone.now(),
        standings=(FinalStanding(player_id="p", nickname="Zoë", member_id=None, score=7, rank=1),),
        league_id=None,
    )


def pending(redis: Redis, reader: recorder.Recorder) -> int:
    """Count the events handed out but not yet confirmed.

    Args:
        redis (Redis): The client.
        reader (recorder.Recorder): Says which stream.

    Returns:
        int: How many.
    """
    summary = redis.xpending(reader.stream, recorder.GROUP)
    return int(summary["pending"])


def test_a_game_that_ends_is_saved_and_confirmed(
    redis: Redis, publish: Publish, reader: recorder.Recorder, game: Game
) -> None:
    """Events of every kind are read; the last one saves the game."""
    publish(
        PlayerJoined(game_id=str(game.pk), seq=1, at=timezone.now(), player_id="p", nickname="Zoë")
    )
    publish(won(game))

    assert reader.step() == 2

    game.refresh_from_db()
    assert game.outcome == "finished"
    assert pending(redis, reader) == 0
    assert reader.step() == 0


def test_games_that_ended_before_the_worker_started_are_saved(
    redis: Redis, publish: Publish, settings: Settings, game: Game
) -> None:
    """A new group starts from the oldest event kept, not from now."""
    publish(won(game))
    worker = recorder.Recorder(redis, prefix=settings.REDIS_PREFIX, name="late", wait_ms=10)

    worker.join()
    worker.join()  # Joining again, after a restart, is harmless.
    worker.step()

    game.refresh_from_db()
    assert game.outcome == "finished"


def test_the_group_comes_back_after_the_stream_expires(
    redis: Redis, publish: Publish, reader: recorder.Recorder, game: Game
) -> None:
    """A quiet day deletes the stream and group; reading mends it."""
    redis.delete(reader.stream)

    assert reader.step() == 0

    publish(won(game))
    assert reader.step() == 1
    game.refresh_from_db()
    assert game.outcome == "finished"


def test_an_event_that_cant_be_read_is_skipped(
    redis: Redis, reader: recorder.Recorder, caplog: pytest.LogCaptureFixture
) -> None:
    """Left unconfirmed, it would come back for ever."""
    redis.xadd(reader.stream, {EVENT_FIELD: b"{not json"})
    redis.xadd(reader.stream, {b"other": b"x"})

    assert reader.step() == 2

    assert pending(redis, reader) == 0
    assert caplog.text.count("can't be read") == 2


def test_an_event_that_cant_be_saved_is_tried_again(
    redis: Redis,
    publish: Publish,
    reader: recorder.Recorder,
    settings: Settings,
    game: Game,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """It stays unconfirmed, and another worker takes it over."""
    publish(won(game))
    record = results.record

    def broken(event: GameEvent) -> bool:
        """Fail the way a lost database connection would.

        Args:
            event (GameEvent): The event.

        Raises:
            RuntimeError: Always, with text that mustn't be logged.
        """
        raise RuntimeError("Zoë")

    monkeypatch.setattr(results, "record", broken)
    reader.step()
    assert pending(redis, reader) == 1
    assert "couldn't be saved: RuntimeError" in caplog.text
    assert "Zoë" not in caplog.text

    monkeypatch.setattr(results, "record", record)
    monkeypatch.setattr(recorder, "STUCK_MS", 0)
    other = recorder.Recorder(redis, prefix=settings.REDIS_PREFIX, name="two", wait_ms=10)
    assert other.step() == 1

    game.refresh_from_db()
    assert game.outcome == "finished"
    assert pending(redis, reader) == 0


def test_a_trimmed_event_left_pending_is_dropped(
    redis: Redis,
    publish: Publish,
    reader: recorder.Recorder,
    game: Game,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An event deleted for age, while unconfirmed, is let go."""
    publish(won(game))
    record = results.record
    monkeypatch.setattr(results, "record", lambda event: 1 / 0)
    reader.step()
    redis.xtrim(reader.stream, maxlen=0)
    monkeypatch.setattr(results, "record", record)
    monkeypatch.setattr(recorder, "STUCK_MS", 0)

    assert reader.step() == 0
    assert pending(redis, reader) == 0


def test_other_redis_errors_are_not_hidden(redis: Redis, reader: recorder.Recorder) -> None:
    """Only a missing group is mended; anything else is raised."""
    redis.delete(reader.stream)
    redis.set(reader.stream, "not a stream")

    with pytest.raises(Exception, match="WRONGTYPE"):
        reader.step()
    with pytest.raises(Exception, match="WRONGTYPE"):
        reader.join()


def test_running_forgets_old_leaderboards_once_a_day(
    reader: recorder.Recorder, game: Game, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It forgets at once, then only after a day has gone by."""
    now = timezone.now()
    # Read once to decide, and once more to note the time it forgot.
    clock = iter(
        [now, now + timedelta(hours=23), now + timedelta(days=1), now + timedelta(days=1)]
    )
    forgot: list[datetime] = []
    beats: list[None] = []

    def forget(at: datetime) -> int:
        """Note when old leaderboards would have been deleted.

        Args:
            at (datetime): The time it was asked to use.

        Returns:
            int: No rows deleted.
        """
        forgot.append(at)
        return 0

    monkeypatch.setattr(results, "forget_old_leaderboards", forget)
    turns = iter([True, True, True, False])

    recorder.run(
        reader,
        going=lambda: next(turns),
        now=lambda: next(clock),
        beat=lambda: beats.append(None),
        pause=lambda: None,
    )

    assert forgot == [now, now + timedelta(days=1)]
    assert len(beats) == 3


@pytest.mark.parametrize(
    ("broken", "error", "tries"),
    [
        ("step", RedisError("Zoë"), 4),
        ("join", RedisError("Zoë"), 3),
        ("forget", DatabaseError('relation "games_standing" does not exist'), 3),
    ],
    ids=["redis-down", "redis-down-at-start", "not-migrated"],
)
def test_trouble_is_reported_once_and_waited_out(
    reader: recorder.Recorder,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    broken: str,
    error: Exception,
    tries: int,
) -> None:
    """The worker keeps going, and shows it is unwell meanwhile.

    Args:
        reader (recorder.Recorder): The worker.
        monkeypatch (pytest.MonkeyPatch): Breaks one part of it.
        caplog (pytest.LogCaptureFixture): What it logs.
        broken (str): Which part fails, twice.
        error (Exception): How it fails.
        tries (int): How often it is called in four turns: reading
            happens every turn, the rest only until they work.
    """
    failures = iter([error, error])
    calls: list[str] = []

    def fail_twice(name: str, works: Callable[..., object]) -> Callable[..., object]:
        """Fail the first two times, then work.

        Args:
            name (str): What is being called, to note.
            works (Callable[..., object]): What to call after that.

        Returns:
            Callable[..., object]: The stand-in.
        """

        def stand_in(*args: object) -> object:
            """Raise the next failure, if there is one.

            Args:
                *args (object): Passed on once it works.

            Returns:
                object: Whatever the real one returns.

            Raises:
                Exception: The first two times.
            """
            calls.append(name)
            for failure in failures:
                raise failure
            return works(*args)

        return stand_in

    if broken == "step":
        monkeypatch.setattr(reader, "step", fail_twice("step", reader.step))
    elif broken == "join":
        monkeypatch.setattr(reader, "join", fail_twice("join", reader.join))
    else:
        monkeypatch.setattr(results, "forget_old_leaderboards", fail_twice("forget", lambda at: 0))
    beats: list[None] = []
    pauses: list[None] = []
    turns = iter([True, True, True, True, False])

    recorder.run(
        reader,
        going=lambda: next(turns),
        now=timezone.now,
        beat=lambda: beats.append(None),
        pause=lambda: pauses.append(None),
    )

    assert calls.count(broken) == tries
    assert (len(pauses), len(beats)) == (2, 2)
    assert caplog.text.count("can't be saved just now") == 1
    assert type(error).__name__ in caplog.text
    assert "Zoë" not in caplog.text
    assert "Results can be saved again" in caplog.text


def test_the_command_saves_what_is_waiting(
    publish: Publish, redis: Redis, settings: Settings, game: Game
) -> None:
    """`--once` reads the stream once, then stops."""
    old = Game.objects.create(organisation=game.organisation, title="Old", code="AAAAA")
    results.record(GameCancelled(game_id=str(old.pk), seq=1, at=timezone.now(), reason="x"))
    Standing.objects.create(game=old, rank=1, nickname="Zoë", score=1)
    Game.objects.filter(pk=old.pk).update(ended_at=timezone.now() - timedelta(days=100))
    publish(won(game))

    call_command("record_results", "--once")

    game.refresh_from_db()
    assert game.outcome == "finished"
    assert not Standing.objects.filter(game=old).exists()
