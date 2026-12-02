"""Smoke test: the game core package installs and imports."""

import game_core


def test_game_core_imports() -> None:
    """The package is importable and carries its version."""
    assert game_core.__version__ == "0.1.0"
