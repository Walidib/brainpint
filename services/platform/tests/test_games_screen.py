"""Tests for what the big screen shows, with no web page involved."""

from dataclasses import replace

import pytest
from game_driver import Driver, clock
from game_strategies import playable_snapshot

from brainpint_platform.games.screen import Screen, Stage, join_names, show
from game_core.scoring import LeaderboardRow


@pytest.fixture
def game() -> Driver:
    """Open the test game: round 1 has two questions, round 2 has one.

    Returns:
        Driver: Its lobby, with "zoe" and "sam", who has double time.
    """
    snapshot = playable_snapshot()
    game = Driver(replace(snapshot, settings=replace(snapshot.settings, max_players=50)))
    game.join("zoe")
    game.join("sam", extra=100)
    return game


def screen(game: Driver, seconds: float) -> Screen:
    """Look at the big screen.

    Args:
        game (Driver): The game.
        seconds (float): When, in seconds from the start.

    Returns:
        Screen: What it shows.
    """
    return show(game.state, clock(seconds))


def ranked(*scores: tuple[str, int, int]) -> Screen:
    """Make the final screen of a game with given results.

    Args:
        scores (tuple[str, int, int]): Nickname, score and rank for
            each player, the best first.

    Returns:
        Screen: The final screen.
    """
    game = Driver(playable_snapshot())
    shown = screen(game, 0)
    rows = tuple(
        LeaderboardRow(player_id=name, nickname=name, score=score, rank=rank)
        for name, score, rank in scores
    )
    return replace(shown, stage=Stage.FINAL, view=replace(shown.view, leaderboard=rows))


def test_the_countdown_is_rounded_up(game: Driver) -> None:
    """It starts at the full time, and 1 is the last second.

    Args:
        game (Driver): A lobby with two players.
    """
    assert (screen(game, 0).stage, screen(game, 0).seconds_left) == (Stage.LOBBY, 0)
    game.start(0)
    assert screen(game, 3).stage is Stage.INTRO
    game.tick(5)

    left = [screen(game, at).seconds_left for at in (5, 5.2, 6, 24.1, 25, 30)]

    assert left == [20, 20, 19, 1, 0, 0]


def test_the_room_waits_for_extra_time_only(game: Driver) -> None:
    """Not for someone whose time is simply up.

    Args:
        game (Driver): A lobby with two players; one has double time.
    """
    game.start(0)
    game.tick(5)
    assert screen(game, 24).waiting_for == 0
    game.answer("zoe", "a", 10)

    assert (screen(game, 25).seconds_left, screen(game, 25).waiting_for) == (0, 1)
    # Their time is up too, and the runner is about to close it.
    assert screen(game, 45).waiting_for == 0


def test_the_answer_gives_way_to_the_leaderboard(game: Driver) -> None:
    """The key changes with it, though the game doesn't.

    Args:
        game (Driver): A lobby with two players.
    """
    game.start(0)
    game.tick(5)
    game.answer("zoe", "a", 6)
    game.answer("sam", "b", 6)
    game.tick(9)

    reveal = screen(game, 16.9)
    assert (reveal.stage, reveal.right_count) == (Stage.REVEAL, 1)
    assert reveal.votes == "A 1 · B 1 · C 0"
    assert screen(game, 17).stage is Stage.REVEAL

    game.tick(17)
    game.tick(57)
    before, after = screen(game, 64.9), screen(game, 65)
    assert (before.stage, after.stage) == (Stage.REVEAL, Stage.LEADERBOARD)
    assert before.key != after.key
    assert after.key == screen(game, 70).key
    assert [row.nickname for row in after.top_rows] == ["zoe", "sam"]


def test_the_key_changes_whenever_the_screen_does(game: Driver) -> None:
    """With each second, and with each answer.

    Args:
        game (Driver): A lobby with two players.
    """
    game.start(0)
    game.tick(5)
    first = screen(game, 10).key
    assert screen(game, 11).key != first
    assert screen(game, 10.9).key == first
    game.answer("zoe", "a", 10)
    assert screen(game, 10).key != first


def test_a_crowd_still_fits(game: Driver) -> None:
    """New players see their names, and the best see theirs.

    Args:
        game (Driver): A lobby with two players.
    """
    assert (len(screen(game, 0).chips), screen(game, 0).more_players) == (2, 0)
    for number in range(28):
        game.join(f"p{number:02}")

    lobby = screen(game, 0)

    assert (len(lobby.chips), lobby.more_players) == (24, 6)
    assert lobby.chips[-1].nickname == "p27"
    assert [chip.colour for chip in lobby.chips[:5]] == ["c", "d", "a", "b", "c"]
    game.start(0)
    game.tick(5)
    game.tick(1_000)
    board = screen(game, 1_000)
    assert (len(board.top_rows), board.more_rows) == (8, 22)


def test_the_podium_has_the_best_three_scores() -> None:
    """Ties share a step, and the number after them is skipped."""
    final = ranked(("Aisha", 9, 1), ("Priya", 8, 2), ("Tom", 8, 2), ("Sam", 7, 4), ("Dave", 3, 5))

    assert final.headline == "Aisha wins! 🎉"
    steps = [(step.rank, step.names, step.score) for step in final.podium]
    assert steps == [(1, "Aisha", 9), (2, "Priya & Tom", 8), (4, "Sam", 7)]


def test_winners_can_tie() -> None:
    """They are announced together."""
    assert ranked(("Priya", 8, 1), ("Tom", 8, 1)).headline == "Priya & Tom tie! 🎉"


def test_nobody_wins_with_no_points() -> None:
    """There is no podium for a score of 0."""
    final = ranked(("Priya", 0, 1), ("Tom", 0, 1))

    assert (final.headline, final.podium) == ("Nobody scored this time!", [])


@pytest.mark.parametrize(
    ("names", "expected"),
    [("A", "A"), ("AB", "A & B"), ("ABC", "A, B & 1 more"), ("ABCDE", "A, B & 3 more")],
)
def test_names_are_joined_in_a_few_words(names: str, expected: str) -> None:
    """Long lists are cut short.

    Args:
        names (str): One letter for each name.
        expected (str): What they become.
    """
    assert join_names(list(names)) == expected
