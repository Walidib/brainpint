"""Tests for the game snapshot: what makes a quiz playable."""

from dataclasses import FrozenInstanceError, replace
from typing import Any

import pytest

from game_core.snapshot import (
    GameSettings,
    GameSnapshot,
    Option,
    Pacing,
    QuestionKind,
    SnapshotError,
)


def options(*option_ids: str) -> tuple[Option, ...]:
    """Build options from their IDs.

    Args:
        *option_ids (str): The IDs, in display order.

    Returns:
        tuple[Option, ...]: One option for each ID.
    """
    return tuple(Option(option_id=option_id, text=option_id) for option_id in option_ids)


def test_a_snapshot_cannot_be_changed(snapshot: GameSnapshot) -> None:
    """The quiz stays as it was when the game started.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    with pytest.raises(FrozenInstanceError):
        snapshot.code = "WXYZ"  # type: ignore[misc]


def test_the_mvp_settings_are_the_defaults() -> None:
    """A game is timed: 5 seconds' intro, 8 for each result."""
    settings = GameSettings(seconds_per_question=30, max_players=10)

    assert settings.pacing is Pacing.TIMED
    assert (settings.round_intro_seconds, settings.reveal_seconds) == (5, 8)
    assert settings.leaderboard_seconds == 8


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"options": options("a")}, "needs 2 to 4 options"),
        ({"options": options(*"abcde")}, "needs 2 to 4 options"),
        ({"kind": QuestionKind.TRUE_FALSE}, "needs 2 options"),
        ({"options": options("a", "a")}, "two options with one ID"),
        ({"correct_option_id": "z"}, "has no right option"),
        ({"seconds": 9}, "needs 10 to 120 seconds"),
        ({"seconds": 121}, "needs 10 to 120 seconds"),
    ],
)
def test_a_broken_question_is_refused(
    snapshot: GameSnapshot, changes: dict[str, Any], message: str
) -> None:
    """Each mistake is named, along with the question's ID.

    Args:
        snapshot (GameSnapshot): A playable game.
        changes (dict[str, Any]): What to break in its first question.
        message (str): Part of the error expected.
    """
    question = snapshot.rounds[0].questions[0]

    with pytest.raises(SnapshotError, match=message) as error:
        replace(question, **changes)

    assert "q1" in str(error.value)


@pytest.mark.parametrize("seconds", [10, 120])
def test_a_question_may_set_its_own_time(snapshot: GameSnapshot, seconds: int) -> None:
    """Both ends of the range are allowed.

    Args:
        snapshot (GameSnapshot): A playable game.
        seconds (int): The time to set.
    """
    assert replace(snapshot.rounds[0].questions[0], seconds=seconds).seconds == seconds


def test_a_round_needs_a_question(snapshot: GameSnapshot) -> None:
    """An empty round is refused.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    with pytest.raises(SnapshotError, match="Round r1 has no questions"):
        replace(snapshot.rounds[0], questions=())


@pytest.mark.parametrize(
    "changes",
    [
        {"seconds_per_question": 9},
        {"seconds_per_question": 121},
        {"max_players": 0},
        {"round_intro_seconds": 0},
        {"reveal_seconds": 0},
        {"leaderboard_seconds": 0},
    ],
)
def test_settings_out_of_range_are_refused(
    snapshot: GameSnapshot, changes: dict[str, Any]
) -> None:
    """Every number has a lowest value.

    Args:
        snapshot (GameSnapshot): A playable game.
        changes (dict[str, Any]): The setting to break.
    """
    with pytest.raises(SnapshotError):
        replace(snapshot.settings, **changes)


def test_a_game_needs_a_round(snapshot: GameSnapshot) -> None:
    """A quiz with no rounds can't be played.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    with pytest.raises(SnapshotError, match="at least one round"):
        replace(snapshot, rounds=())


def test_rounds_and_questions_cannot_repeat(snapshot: GameSnapshot) -> None:
    """A question can't come back, even in a different round.

    Args:
        snapshot (GameSnapshot): A playable game.
    """
    first = snapshot.rounds[0]

    with pytest.raises(SnapshotError, match="Two rounds"):
        replace(snapshot, rounds=(first, first))
    with pytest.raises(SnapshotError, match="Two questions"):
        replace(snapshot, rounds=(first, replace(first, round_id="other")))
