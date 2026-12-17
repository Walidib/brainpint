"""Tests for saving how games ended, and forgetting who played."""

import uuid
from datetime import datetime, timedelta

import pytest
from django.db import IntegrityError
from django.utils import timezone

from brainpint_platform.accounts.models import User
from brainpint_platform.games import results
from brainpint_platform.games.models import Game, Standing
from game_core.events import FinalStanding, GameCancelled, GameEvent, GameFinished, PlayerJoined

pytestmark = pytest.mark.django_db


@pytest.fixture
def game(host: User) -> Game:
    """Make a game the host opened, which hasn't ended.

    Args:
        host (User): The Red Lion's owner.

    Returns:
        Game: "Friday quiz", code "BX4TK".
    """
    assert host.organisation is not None
    return Game.objects.create(
        organisation=host.organisation, title="Friday quiz", code="BX4TK", created_by=host
    )


def finished(game: Game, *rows: tuple[str, int, int], at: datetime | None = None) -> GameFinished:
    """Build the event for a game's last question being revealed.

    Args:
        game (Game): The game.
        *rows (tuple[str, int, int]): Each player's nickname, score
            and rank.
        at (datetime | None): When; now if None.

    Returns:
        GameFinished: The event.
    """
    return GameFinished(
        game_id=str(game.pk),
        seq=40,
        at=at or timezone.now(),
        standings=tuple(
            FinalStanding(
                player_id=f"p{index}", nickname=nickname, member_id=None, score=score, rank=rank
            )
            for index, (nickname, score, rank) in enumerate(rows)
        ),
        league_id=None,
    )


def test_a_finished_game_is_saved_with_its_leaderboard(game: Game) -> None:
    """The game gets its outcome, and each player a row."""
    event = finished(game, ("Zoë", 7, 1), ("Sam", 7, 1), ("Ali", 3, 3))

    assert results.record(event) is True

    game.refresh_from_db()
    assert game.outcome == Game.Outcome.FINISHED
    assert game.ended_at == event.at
    assert (game.player_count, game.top_score) == (3, 7)
    rows = [(row.rank, row.nickname, row.score) for row in game.standings.all()]
    assert rows == [(1, "Sam", 7), (1, "Zoë", 7), (3, "Ali", 3)]


def test_saving_the_same_game_twice_changes_nothing(game: Game) -> None:
    """The stream may hand over an event again, after a restart."""
    assert results.record(finished(game, ("Zoë", 7, 1))) is True

    assert results.record(finished(game, ("Zoë", 9, 1), ("Sam", 1, 2))) is False

    game.refresh_from_db()
    assert (game.player_count, game.top_score) == (1, 7)
    assert game.standings.count() == 1


def test_a_cancelled_game_has_no_leaderboard(game: Game) -> None:
    """Ending early announces no standings, so none are saved."""
    at = timezone.now()

    assert results.record(GameCancelled(game_id=str(game.pk), seq=5, at=at, reason="host_ended"))

    game.refresh_from_db()
    assert (game.outcome, game.ended_at) == (Game.Outcome.CANCELLED, at)
    assert (game.player_count, game.top_score) == (None, None)
    assert not game.standings.exists()


def test_a_cancelled_game_stays_cancelled(game: Game) -> None:
    """Whichever ending is saved first is the one that counts."""
    results.record(GameCancelled(game_id=str(game.pk), seq=5, at=timezone.now(), reason="x"))

    assert results.record(finished(game, ("Zoë", 7, 1))) is False

    game.refresh_from_db()
    assert game.outcome == Game.Outcome.CANCELLED


def test_a_game_nobody_played_has_no_top_score(game: Game) -> None:
    """With no players, there is no winning score."""
    results.record(finished(game))

    game.refresh_from_db()
    assert (game.outcome, game.player_count, game.top_score) == ("finished", 0, None)


@pytest.mark.parametrize(
    "event",
    [
        PlayerJoined(game_id="", seq=1, at=timezone.now(), player_id="p", nickname="Zoë"),
        GameCancelled(game_id="not-a-uuid", seq=1, at=timezone.now(), reason="x"),
        GameCancelled(game_id=str(uuid.uuid4()), seq=1, at=timezone.now(), reason="x"),
    ],
    ids=["another-kind-of-event", "not-one-of-ours", "not-in-the-database"],
)
def test_other_events_are_left_alone(game: Game, event: GameEvent) -> None:
    """Only the end of a game Django knows is saved.

    Args:
        game (Game): A game that hasn't ended.
        event (GameEvent): An event that isn't for it.
    """
    assert results.record(event) is False

    game.refresh_from_db()
    assert game.outcome == ""


def test_old_leaderboards_are_forgotten(host: User, game: Game) -> None:
    """After 90 days the names go, but the game's summary stays."""
    now = timezone.now()
    results.record(finished(game, ("Zoë", 7, 1), at=now - timedelta(days=91)))
    recent = Game.objects.create(organisation=game.organisation, title="Recent", code="AAAAA")
    results.record(finished(recent, ("Sam", 2, 1), at=now - timedelta(days=89)))

    assert results.forget_old_leaderboards(now) == 1

    assert list(Standing.objects.values_list("nickname", flat=True)) == ["Sam"]
    game.refresh_from_db()
    assert (game.outcome, game.player_count, game.top_score) == ("finished", 1, 7)
    assert results.is_forgotten(game, now) is True
    assert results.is_forgotten(recent, now) is False


def test_a_game_that_hasnt_ended_isnt_forgotten(game: Game) -> None:
    """Only an end time starts the 90 days."""
    assert results.is_forgotten(game, timezone.now()) is False


def test_an_outcome_needs_an_end_time(game: Game) -> None:
    """The database refuses an ending with no time."""
    with pytest.raises(IntegrityError):
        Game.objects.filter(pk=game.pk).update(outcome="finished")


def test_an_end_time_needs_an_outcome(game: Game) -> None:
    """A time without an outcome would leave the game half recorded."""
    with pytest.raises(IntegrityError):
        Game.objects.filter(pk=game.pk).update(ended_at=timezone.now())


def test_a_place_starts_at_one(game: Game) -> None:
    """Rank 0 can't be saved."""
    with pytest.raises(IntegrityError):
        Standing.objects.create(game=game, rank=0, nickname="Zoë", score=1)


def test_a_place_reads_as_on_the_leaderboard(game: Game) -> None:
    """The admin and debugging show it plainly."""
    assert str(Standing(game=game, rank=1, nickname="Zoë", score=7)) == "1. Zoë (7)"
