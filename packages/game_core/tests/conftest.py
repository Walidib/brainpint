"""Fixtures shared by the game core's tests."""

import pytest
from game_driver import Driver

from game_core.snapshot import GameSettings, GameSnapshot, Option, Question, Round


def _question(question_id: str) -> Question:
    """Build a question whose right answer is always option "a".

    Args:
        question_id (str): Its ID.

    Returns:
        Question: A question with the options "a", "b" and "c".
    """
    return Question(
        question_id=question_id,
        prompt=f"What is the answer to {question_id}?",
        options=tuple(Option(option_id=letter, text=letter.upper()) for letter in "abc"),
        correct_option_id="a",
    )


@pytest.fixture
def snapshot() -> GameSnapshot:
    """Build a small game: two questions, then a round of one.

    Returns:
        GameSnapshot: A timed game with 20 seconds per question.
    """
    return GameSnapshot(
        game_id="game-1",
        code="ABCD",
        rounds=(
            Round(
                round_id="r1",
                title="Music",
                category="music",
                questions=(_question("q1"), _question("q2")),
            ),
            Round(round_id="r2", title="Film", category="film", questions=(_question("q3"),)),
        ),
        settings=GameSettings(seconds_per_question=20, max_players=4),
    )


@pytest.fixture
def game(snapshot: GameSnapshot) -> Driver:
    """Open a lobby nobody has joined yet.

    Args:
        snapshot (GameSnapshot): The game to play.

    Returns:
        Driver: The game, ready for inputs.
    """
    return Driver(snapshot)
