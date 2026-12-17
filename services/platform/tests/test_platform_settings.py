"""Tests for the platform settings.

Production must refuse to start without its secrets, and every other
environment must work with no `.env` file at all.
"""

import runpy
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.handlers.asgi import ASGIHandler
from django.core.handlers.wsgi import WSGIHandler

from brainpint_platform import settings

PRODUCTION_ENV = {
    "BRAINPINT_ENV": "production",
    "DJANGO_SECRET_KEY": "x" * 50,
    "DJANGO_ALLOWED_HOSTS": "quiz.example.com, www.quiz.example.com",
    "DATABASE_URL": "postgresql://user:password@db.example.com:5432/brainpint",
    "REDIS_URL": "redis://redis.example.com:6379/0",
    "PLAYER_URL": "https://play.example.com/",
}


def load_settings(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> dict[str, Any]:
    """Run the settings module afresh with only the given variables set.

    Clears every variable the settings read before setting `env`, so a
    developer's own environment can't change the result. The module is
    run in a fresh namespace and does not touch the settings the test
    run itself is using.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets and clears the
            variables for the current test only.
        env (dict[str, str]): The environment variables to set, by
            name.

    Returns:
        dict[str, Any]: The settings module's globals, by name.
    """
    for name in (*PRODUCTION_ENV, "DJANGO_DEBUG"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return runpy.run_path(settings.__file__)


def test_development_defaults_need_no_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """With nothing set, settings use the Compose database, debug on.

    Args:
        monkeypatch (pytest.MonkeyPatch): Clears the environment.
    """
    loaded = load_settings(monkeypatch, {})

    assert loaded["DEBUG"] is True
    assert loaded["ALLOWED_HOSTS"] == ["brainpint.local", "localhost", "127.0.0.1", "[::1]"]
    assert loaded["DATABASES"]["default"]["PORT"] == 5434
    assert loaded["REDIS_URL"] == "redis://localhost:6380/0"
    assert loaded["PLAYER_URL"] == "http://localhost:8001"


def test_production_reads_everything_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Production turns debug off and uses secure cookies.

    It also takes its hosts and database from the environment.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets the production
            environment.
    """
    loaded = load_settings(monkeypatch, PRODUCTION_ENV)

    assert loaded["DEBUG"] is False
    assert loaded["SECRET_KEY"] == "x" * 50
    assert loaded["ALLOWED_HOSTS"] == ["quiz.example.com", "www.quiz.example.com"]
    assert loaded["DATABASES"]["default"]["HOST"] == "db.example.com"
    assert loaded["SESSION_COOKIE_SECURE"] is True
    assert loaded["CSRF_COOKIE_SECURE"] is True


@pytest.mark.parametrize(
    "missing",
    ["DJANGO_SECRET_KEY", "DJANGO_ALLOWED_HOSTS", "DATABASE_URL", "REDIS_URL", "PLAYER_URL"],
)
def test_production_refuses_to_start_without_a_required_setting(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    """Each required production setting stops start-up when missing.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets the production
            environment without the missing variable.
        missing (str): The variable left out; the error names it.
    """
    env = {name: value for name, value in PRODUCTION_ENV.items() if name != missing}

    with pytest.raises(ImproperlyConfigured, match=missing):
        load_settings(monkeypatch, env)


def test_production_refuses_a_short_secret_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """A short secret key is as bad as none in production.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets the production
            environment with a short key.
    """
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        load_settings(monkeypatch, {**PRODUCTION_ENV, "DJANGO_SECRET_KEY": "too-short"})


def test_unknown_environment_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """A typo in BRAINPINT_ENV fails instead of falling back silently.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets the misspelt
            environment name.
    """
    with pytest.raises(ImproperlyConfigured, match="BRAINPINT_ENV"):
        load_settings(monkeypatch, {"BRAINPINT_ENV": "prod"})


@pytest.mark.parametrize(
    ("value", "expected"),
    [("true", True), ("1", True), (" Yes ", True), ("on", True), ("false", False), ("0", False)],
)
def test_django_debug_flag_is_read_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, value: str, *, expected: bool
) -> None:
    """DJANGO_DEBUG overrides the environment's default either way.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets DJANGO_DEBUG.
        value (str): The raw value given to DJANGO_DEBUG.
        expected (bool): The DEBUG setting that value should give.
    """
    loaded = load_settings(monkeypatch, {"DJANGO_DEBUG": value})

    assert loaded["DEBUG"] is expected


def test_wsgi_and_asgi_entry_points_load() -> None:
    """Gunicorn and ASGI servers can import the application objects."""
    from brainpint_platform import asgi, wsgi

    assert isinstance(wsgi.application, WSGIHandler)
    assert isinstance(asgi.application, ASGIHandler)
