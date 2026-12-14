"""Tests for scores and the leaderboard, without playing a game."""

from dataclasses import replace

from game_core.scoring import leaderboard, scores
from game_core.snapshot import GameSnapshot
from game_core.state import GameState, Player, PlayerResult, QuestionResult


def closed(question_id: str, correct: str, wrong: str = "") -> QuestionResult:
    """Build a closed question's results.

    Args:
        question_id (str): The question.
        correct (str): The IDs of the players who were right, one
            letter each.
        wrong (str): The IDs of those who were wrong.

    Returns:
        QuestionResult: The results.
    """
    return QuestionResult(
        question_id=question_id,
        player_results=tuple(
            PlayerResult(
                player_id=player_id,
                option_id="a" if player_id in correct else "b",
                correct=player_id in correct,
            )
            for player_id in correct + wrong
        ),
    )


def test_a_correct_answer_is_one_point() -> None:
    """Wrong answers are worth nothing, and cost nothing."""
    score = scores([closed("q1", "xy", "z"), closed("q2", "x", "yz")])

    assert (score["x"], score["y"], score["z"]) == (2, 1, 0)


def test_tied_players_share_a_rank_and_the_next_is_skipped(snapshot: GameSnapshot) -> None:
    """Ranks go 1, 1, 3, 4, with ties in nickname order ignoring case.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    state = GameState(
        snapshot=snapshot,
        players=(
            Player(player_id="z", nickname="Zed"),
            Player(player_id="b", nickname="bea"),
            Player(player_id="c", nickname="Cal"),
            Player(player_id="d", nickname="Dot"),
        ),
        results=(closed("q1", "zbc", "d"), closed("q2", "zb", "cd")),
    )

    board = [(row.rank, row.nickname, row.score) for row in leaderboard(state)]

    assert board == [(1, "bea", 2), (1, "Zed", 2), (3, "Cal", 1), (4, "Dot", 0)]


def test_everyone_is_listed_even_with_no_results(snapshot: GameSnapshot) -> None:
    """Before any question closes, everyone is joint first on 0.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    state = GameState(snapshot=snapshot)
    assert leaderboard(state) == ()

    players = tuple(Player(player_id=name, nickname=name) for name in "ab")
    board = leaderboard(replace(state, players=players))

    assert [(row.rank, row.score) for row in board] == [(1, 0), (1, 0)]
