"""Tests for what each screen may see."""

from dataclasses import asdict, replace

import pytest
from game_driver import Driver, clock

from game_core.snapshot import GameSnapshot
from game_core.state import Phase
from game_core.views import BigScreenView, PlayerView, big_screen_view, player_view


def my_view(game: Driver, player_id: str) -> PlayerView:
    """Build a view for a player who is in the game.

    Args:
        game (Driver): The game.
        player_id (str): The player.

    Returns:
        PlayerView: What their phone shows.
    """
    view = player_view(game.state, player_id)
    assert view is not None
    return view


@pytest.fixture
def playing(game: Driver) -> Driver:
    """Open the first question to Sam, and to Ali with extra time.

    Args:
        game (Driver): An empty lobby.

    Returns:
        Driver: A game with its first question open from second 5.
    """
    game.join("p1", nickname="Sam")
    game.join("p2", nickname="Ali", extra=100)
    game.start(0)
    game.tick(5)
    return game


def test_the_lobby_shows_who_has_joined(game: Driver) -> None:
    """There is no round, question or leaderboard to show yet.

    Args:
        game (Driver): An empty lobby.
    """
    game.join("p1", nickname="Sam")

    assert big_screen_view(game.state) == BigScreenView(
        version=1,
        phase=Phase.LOBBY,
        code="ABCD",
        round=None,
        question=None,
        closes_at=None,
        players=("Sam",),
        answered_count=0,
        option_counts=(),
        leaderboard=(),
        leaderboard_at=None,
    )


def test_a_round_intro_does_not_show_the_question(game: Driver) -> None:
    """Only the round's title and place in the game.

    Args:
        game (Driver): An empty lobby.
    """
    game.join("p1")
    game.start(0)

    view = big_screen_view(game.state)

    assert view.round is not None
    assert (view.round.number, view.round.count, view.round.title) == (1, 2, "Music")
    assert (view.round.questions, view.round.seconds) == (2, 20)
    assert view.question is None
    assert view.closes_at is None
    assert my_view(game, "p1").question is None


def test_an_open_question_hides_the_answer(playing: Driver) -> None:
    """Options have letters, and nothing says which is right.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.answer("p1", "b", 6)

    big, sam = big_screen_view(playing.state), my_view(playing, "p1")

    assert big.question is not None
    assert [option.letter for option in big.question.options] == ["A", "B", "C"]
    assert (big.question.number, big.question.count) == (1, 2)
    assert big.question.correct_option_id is None
    assert (big.answered_count, big.option_counts, big.leaderboard) == (1, (), ())
    assert sam.question == big.question
    assert (sam.chosen_option_id, sam.correct) == ("b", None)


def test_extra_time_is_shown_only_to_its_player(playing: Driver) -> None:
    """The big screen counts down to the base deadline.

    Args:
        playing (Driver): A game with its first question open.
    """
    assert big_screen_view(playing.state).closes_at == clock(25)
    assert my_view(playing, "p1").answer_by == clock(25)
    assert my_view(playing, "p2").answer_by == clock(45)
    assert "allowance" not in str(asdict(big_screen_view(playing.state)))
    assert "allowance" not in str(asdict(my_view(playing, "p1")))


def test_both_screens_show_the_last_three_seconds(playing: Driver) -> None:
    """Once everyone has answered, the countdown drops for all.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.answer("p1", "a", 6)
    playing.answer("p2", "a", 10)

    assert big_screen_view(playing.state).closes_at == clock(13)
    assert my_view(playing, "p1").answer_by == clock(13)
    assert my_view(playing, "p2").answer_by == clock(13)


def test_a_closed_question_shows_the_answer_and_results(playing: Driver) -> None:
    """Each player gets their own result, score and rank.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.answer("p1", "b", 6)
    playing.answer("p2", "a", 10)
    playing.tick(13)

    big = big_screen_view(playing.state)
    sam, ali = my_view(playing, "p1"), my_view(playing, "p2")

    assert big.question is not None
    assert big.question.correct_option_id == "a"
    assert [(count.option_id, count.count) for count in big.option_counts] == [
        ("a", 1),
        ("b", 1),
        ("c", 0),
    ]
    assert [row.nickname for row in big.leaderboard] == ["Ali", "Sam"]
    assert (sam.chosen_option_id, sam.correct, sam.score, sam.rank) == ("b", False, 0, 2)
    assert (ali.chosen_option_id, ali.correct, ali.score, ali.rank) == ("a", True, 1, 1)
    assert (big.closes_at, sam.answer_by) == (None, None)


def test_joining_during_the_reveal_gives_no_result(playing: Driver) -> None:
    """They weren't asked, so they were neither right nor wrong.

    Args:
        playing (Driver): A game with its first question open.
    """
    playing.tick(45)
    playing.join("late", 46)

    late = my_view(playing, "late")

    assert (late.chosen_option_id, late.correct, late.score) == (None, None, 0)


def test_someone_who_has_not_joined_sees_nothing(playing: Driver) -> None:
    """There is no view to give them.

    Args:
        playing (Driver): A game with its first question open.
    """
    assert player_view(playing.state, "nobody") is None


def test_a_round_whose_questions_differ_has_no_single_time(snapshot: GameSnapshot) -> None:
    """Saying "20 seconds each" would be wrong.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    first, *others = snapshot.rounds
    slower = replace(first.questions[0], seconds=60)
    first = replace(first, questions=(slower, *first.questions[1:]))
    game = Driver(replace(snapshot, rounds=(first, *others)))
    game.join("p1")
    game.start(0)

    view = big_screen_view(game.state)

    assert view.round is not None
    assert view.round.seconds is None


def test_the_leaderboard_follows_the_last_answer_of_a_round(playing: Driver) -> None:
    """Not every answer, and not the game's last.

    Args:
        playing (Driver): Round 1 has two questions, round 2 has one.
    """
    playing.tick(45)
    assert big_screen_view(playing.state).leaderboard_at is None
    assert playing.due() == 53

    playing.tick(53)
    assert big_screen_view(playing.state).leaderboard_at is None
    playing.tick(200)
    assert playing.state.phase is Phase.QUESTION_CLOSED
    assert big_screen_view(playing.state).leaderboard_at == clock(208)
    assert playing.due() == 216

    playing.tick(216)
    playing.tick(221)
    playing.tick(400)
    assert playing.state.phase is Phase.QUESTION_CLOSED
    assert big_screen_view(playing.state).leaderboard_at is None
    assert playing.due() == 408
