"""Tests for the game API's /healthz endpoint."""

from fastapi.testclient import TestClient

from game_api.main import create_app
from game_api.settings import Settings


def test_healthz_reports_ok_when_redis_answers() -> None:
    """A reachable Redis gives 200 and an ok status.

    Uses the Redis from Docker Compose locally, or the CI service.
    """
    with TestClient(create_app()) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "redis": "ok"}


def test_healthz_reports_503_when_redis_is_down() -> None:
    """An unreachable Redis gives 503, so probes stop the traffic."""
    settings = Settings(redis_url="redis://127.0.0.1:1/0", redis_timeout_seconds=0.5)

    with TestClient(create_app(settings)) as client:
        response = client.get("/healthz")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "redis": "unavailable"}
