"""Fixtures shared by the game core's tests."""

import pytest
from game_driver import Driver
from game_strategies import playable_snapshot

from game_core.snapshot import GameSnapshot


@pytest.fixture
def snapshot() -> GameSnapshot:
    """Build a small game: two questions, then a round of one.

    Returns:
        GameSnapshot: A timed game with 20 seconds per question.
    """
    return playable_snapshot()


@pytest.fixture
def game(snapshot: GameSnapshot) -> Driver:
    """Open a lobby nobody has joined yet.

    Args:
        snapshot (GameSnapshot): The game to play.

    Returns:
        Driver: The game, ready for inputs.
    """
    return Driver(snapshot)
