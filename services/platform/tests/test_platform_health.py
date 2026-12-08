"""Tests for the platform's /healthz endpoint."""

from typing import NoReturn

import pytest
from django.db import OperationalError
from django.test import Client

from brainpint_platform import views


@pytest.mark.django_db
def test_healthz_reports_ok_when_the_database_answers(client: Client) -> None:
    """A reachable database gives 200 and an ok status.

    Args:
        client (Client): Django's test client, from pytest-django.
    """
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


class _BrokenConnection:
    """Stands in for `django.db.connection` when PostgreSQL is down."""

    def cursor(self) -> NoReturn:
        """Fail the way Django does when PostgreSQL can't be reached.

        Raises:
            OperationalError: Always.
        """
        raise OperationalError("connection refused")


def test_healthz_reports_503_when_the_database_is_down(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unreachable database gives 503, so probes stop the traffic.

    Args:
        client (Client): Django's test client, from pytest-django.
        monkeypatch (pytest.MonkeyPatch): Swaps in the broken
            connection for this test only.
    """
    monkeypatch.setattr(views, "connection", _BrokenConnection())

    response = client.get("/healthz")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unavailable"}


@pytest.mark.django_db
def test_healthz_answers_on_the_local_host_name(client: Client) -> None:
    """The site is reachable as brainpint.local in development.

    Args:
        client (Client): Django's test client, from pytest-django.
    """
    response = client.get("/healthz", headers={"host": "brainpint.local:8080"})

    assert response.status_code == 200


def test_unknown_host_names_are_refused(client: Client) -> None:
    """Host names outside ALLOWED_HOSTS get 400, not the site.

    Args:
        client (Client): Django's test client, from pytest-django.
    """
    response = client.get("/healthz", headers={"host": "evil.example.com"})

    assert response.status_code == 400


def test_healthz_only_answers_get(client: Client) -> None:
    """Other methods are refused rather than treated as a health check.

    Args:
        client (Client): Django's test client, from pytest-django.
    """
    response = client.post("/healthz")

    assert response.status_code == 405


def test_static_files_are_served_without_signing_in(client: Client) -> None:
    """WhiteNoise serves the admin's CSS to anyone, signed in or not.

    Static files are answered by WhiteNoise before the sign-in check,
    so the admin's sign-in page is styled too.

    Args:
        client (Client): Django's test client, signed out.
    """
    response = client.get("/static/admin/css/base.css")

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/css")
