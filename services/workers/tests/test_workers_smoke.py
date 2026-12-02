"""Smoke test: the workers package installs and imports."""

import workers


def test_workers_imports() -> None:
    """The package is importable and carries its version."""
    assert workers.__version__ == "0.1.0"
