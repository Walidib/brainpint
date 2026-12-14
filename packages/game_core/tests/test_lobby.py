"""Tests for joining, starting and ending a game."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from game_driver import Driver, clock

from game_core.events import GameCancelled, GameStarted, PlayerJoined, RoundStarted
from game_core.inputs import Tick
from game_core.rules import Refusal
from game_core.snapshot import GameSnapshot
from game_core.state import Phase


def test_joining_adds_a_player_and_says_so(game: Driver) -> None:
    """The nickname is trimmed, and the event has no private details.

    Args:
        game (Driver): An empty lobby.
    """
    assert game.join("p1", 1, nickname="  Sam  ", extra=50, member_id="m1") is None

    player = game.state.player("p1")
    assert player is not None
    assert (player.nickname, player.time_allowance, player.member_id) == ("Sam", 50, "m1")
    assert game.events == [
        PlayerJoined(game_id="game-1", seq=1, at=clock(1), player_id="p1", nickname="Sam")
    ]
    assert game.events[0].key == "game-1:1:player.joined"


@pytest.mark.parametrize(
    "nickname",
    [
        "",
        "   ",
        "x" * 21,
        "Sam\nBob",
        "Sam\x00",
        "\u200b",  # A zero-width space alone would look blank.
        "\u200d",  # So would a joiner alone.
        "\u200d \u200d",  # Or joiners around a space.
        "\u0308",  # Or an accent with no letter under it.
        "\u3164",  # A Hangul filler counts as a letter, but is blank.
        "\u202emaS",  # Right-to-left override: shows reversed.
    ],
)
def test_a_bad_nickname_is_refused(game: Driver, nickname: str) -> None:
    """Empty, too long, or with hidden characters.

    Args:
        game (Driver): An empty lobby.
        nickname (str): The nickname to try.
    """
    assert game.join("p1", nickname=nickname) is Refusal.NICKNAME_INVALID


@pytest.mark.parametrize("nickname", ["x" * 20, "Zoë", "محمد", "👩\u200d🚀"])
def test_a_nickname_can_use_any_script_or_emoji(game: Driver, nickname: str) -> None:
    """Twenty characters is allowed, and so is a joined-up emoji.

    Args:
        game (Driver): An empty lobby.
        nickname (str): The nickname to try.
    """
    assert game.join("p1", nickname=nickname) is None


@pytest.mark.parametrize(
    ("first", "second"),
    [("Sam", "sAM"), ("Straße", "STRASSE"), ("Zoë", "Zoe\u0308"), ("Sam", "Sa\u200dm")],
)
def test_nicknames_that_look_alike_are_the_same(game: Driver, first: str, second: str) -> None:
    """Case, accents typed another way and joiners make no difference.

    Args:
        game (Driver): An empty lobby.
        first (str): The nickname already in the game.
        second (str): The one that clashes with it.
    """
    game.join("p1", nickname=first)

    assert game.join("p2", nickname=second) is Refusal.NICKNAME_TAKEN


def test_a_player_joins_once_and_the_game_fills_up(game: Driver) -> None:
    """The test game has room for four.

    Args:
        game (Driver): An empty lobby.
    """
    for number in range(4):
        game.join(f"p{number}")

    assert game.join("p0", nickname="Another") is Refusal.ALREADY_JOINED
    assert game.join("p5") is Refusal.GAME_FULL
    assert len(game.state.players) == 4


def test_starting_introduces_the_first_round(game: Driver) -> None:
    """One input gives two events, in order, with the same number.

    Args:
        game (Driver): An empty lobby.
    """
    assert game.start() is Refusal.NO_PLAYERS
    game.join("p1")
    game.events.clear()

    assert game.start(10) is None

    assert game.state.phase is Phase.ROUND_INTRO
    assert game.events == [
        GameStarted(game_id="game-1", seq=2, at=clock(10), player_count=1),
        RoundStarted(
            game_id="game-1",
            seq=2,
            at=clock(10),
            round_index=0,
            round_count=2,
            title="Music",
            category="music",
        ),
    ]
    assert game.start(11) is Refusal.WRONG_PHASE


def test_the_lobby_waits_for_the_host(game: Driver) -> None:
    """Time passing doesn't start a game, and nor does Advance.

    Args:
        game (Driver): An empty lobby.
    """
    game.join("p1")

    game.tick(100_000)

    assert game.due() is None
    assert game.advance() is Refusal.WRONG_PHASE
    assert game.state.phase is Phase.LOBBY


@pytest.mark.parametrize("ticks", [(), (5,), (5, 25)])
def test_the_host_can_end_the_game_in_any_phase(game: Driver, ticks: tuple[int, ...]) -> None:
    """Afterwards everything is refused, and ticks change nothing.

    Args:
        game (Driver): An empty lobby.
        ticks (tuple[int, ...]): When to move on before ending it.
    """
    game.join("p1")
    game.start()
    for at in ticks:
        game.tick(at)

    assert game.end(30) is None

    cancelled = game.state
    assert cancelled.phase is Phase.CANCELLED
    assert game.events[-1] == GameCancelled(
        game_id="game-1", seq=cancelled.version, at=clock(30), reason="host_ended"
    )
    assert game.due() is None
    game.tick(100_000)
    refusals = {
        game.join("p2"),
        game.start(),
        game.answer("p1", "a", 31),
        game.advance(),
        game.end(),
    }
    assert refusals == {Refusal.GAME_OVER}
    assert game.state is cancelled


def test_a_lobby_can_be_cancelled(game: Driver) -> None:
    """The host may give up before anyone joins.

    Args:
        game (Driver): An empty lobby.
    """
    assert game.end() is None
    assert game.state.phase is Phase.CANCELLED


def test_an_input_needs_a_time_zone() -> None:
    """A time without one can't be compared safely with a deadline."""
    with pytest.raises(ValueError, match="needs a time zone"):
        Tick(at=datetime(2026, 12, 14, 20, 0, tzinfo=UTC).replace(tzinfo=None))


def test_a_smaller_plan_means_a_smaller_game(snapshot: GameSnapshot) -> None:
    """The limit comes from the snapshot's settings.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    game = Driver(replace(snapshot, settings=replace(snapshot.settings, max_players=1)))
    game.join("p1")

    assert game.join("p2") is Refusal.GAME_FULL
