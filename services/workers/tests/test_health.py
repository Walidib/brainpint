"""Tests for the worker's settings and its health check."""

import subprocess
import sys

import pytest
from pydantic import ValidationError

from workers.health import OLDEST_SECONDS, is_healthy
from workers.settings import Settings


def test_a_worker_that_looked_lately_is_healthy(settings: Settings) -> None:
    """The file's age is what counts.

    Args:
        settings (Settings): Where the file is.
    """
    settings.heartbeat_file.touch()
    touched = settings.heartbeat_file.stat().st_mtime

    assert is_healthy(settings, touched + OLDEST_SECONDS)
    assert not is_healthy(settings, touched + OLDEST_SECONDS + 1)


def test_a_worker_that_never_looked_is_not_healthy(settings: Settings) -> None:
    """There is no file yet.

    Args:
        settings (Settings): Where the file would be.
    """
    assert not is_healthy(settings, 0)


@pytest.mark.parametrize(("alive", "code"), [(True, 0), (False, 1)])
def test_the_command_answers_with_its_exit_code(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, alive: bool, code: int
) -> None:
    """That is all Docker looks at.

    Args:
        settings (Settings): Where the file is.
        monkeypatch (pytest.MonkeyPatch): Tells the command where.
        alive (bool): Whether the worker has just looked.
        code (int): The exit code to expect.
    """
    monkeypatch.setenv("HEARTBEAT_FILE", str(settings.heartbeat_file))
    if alive:
        settings.heartbeat_file.touch()

    done = subprocess.run([sys.executable, "-m", "workers.health"], check=False)

    assert done.returncode == code


def test_production_needs_its_own_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty address counts as none.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets the environment.
    """
    monkeypatch.setenv("BRAINPINT_ENV", "production")
    monkeypatch.setenv("REDIS_URL", "redis://redis.example.com:6379/0")
    assert Settings().brainpint_env == "production"
    monkeypatch.setenv("REDIS_URL", "")

    with pytest.raises(ValidationError, match="REDIS_URL"):
        Settings()
