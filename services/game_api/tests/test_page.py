"""Tests for sending the player page to phones.

They use a stand-in page, so they don't need Node. The real one has its
own tests in `frontend/player`.
"""

import json
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from game_api.main import create_app
from game_api.play import PlayerState
from game_api.settings import BUILT_PAGE, Settings


@pytest.fixture
def phone(tmp_path: Path) -> TestClient:
    """Open the app with a stand-in page.

    Args:
        tmp_path (Path): An empty folder for the page.

    Returns:
        TestClient: A phone's browser. The app isn't started, as the
            page needs no Redis.
    """
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<h1>Join</h1>")
    (tmp_path / "assets" / "app-1a2b.js").write_text("play()")
    return TestClient(create_app(Settings(player_page=tmp_path)))


@pytest.mark.parametrize("address", ["/join", "/join/BX4TK"])
def test_the_page_is_the_same_with_or_without_a_code(phone: TestClient, address: str) -> None:
    """The QR code's address holds the code; a typed one doesn't.

    Args:
        phone (TestClient): A phone's browser.
        address (str): Where it goes.
    """
    page = phone.get(address)

    assert (page.status_code, page.text) == (200, "<h1>Join</h1>")
    assert page.headers["Content-Type"].startswith("text/html")
    assert page.headers["Cache-Control"] == "no-cache"
    assert page.headers["Referrer-Policy"] == "no-referrer"


def test_only_our_own_scripts_may_run(phone: TestClient) -> None:
    """The token is kept where a stranger's script could read it.

    Args:
        phone (TestClient): A phone's browser.
    """
    rules = phone.get("/join").headers["Content-Security-Policy"].split("; ")

    assert {"default-src 'none'", "script-src 'self'", "connect-src 'self'"} <= set(rules)
    assert not any("unsafe" in rule or "*" in rule for rule in rules)


def test_assets_are_kept_for_ever(phone: TestClient) -> None:
    """Their names change with their contents, but a 404 may not last.

    Args:
        phone (TestClient): A phone's browser.
    """
    asset = phone.get("/assets/app-1a2b.js")

    assert asset.text == "play()"
    assert "immutable" in asset.headers["Cache-Control"]
    for missing in ("/assets/app-9z9z.js", "/assets/..%2Findex.html"):
        lost = phone.get(missing)
        assert (lost.status_code, lost.headers.get("Cache-Control")) == (404, None)


def test_a_page_that_is_not_built_says_so(tmp_path: Path) -> None:
    """A developer running it outside Docker is told what to do.

    Args:
        tmp_path (Path): A folder with no page in it.
    """
    page = TestClient(create_app(Settings(player_page=tmp_path))).get("/join")

    assert page.status_code == 503
    assert "npm run build" in page.json()["message"]


def test_the_page_is_tested_with_what_the_api_really_sends() -> None:
    """The TypeScript tests start from an example; this checks it.

    If a field is added, renamed or removed here, the example has to
    follow, and then the page's own tests and types do too.
    """
    example = json.loads((BUILT_PAGE.parent / "tests" / "example-state.json").read_text())
    state = TypeAdapter(PlayerState)

    again = state.dump_python(state.validate_python(example), mode="json")

    assert again == example
    assert datetime.fromisoformat(example["now"]).tzinfo is not None
