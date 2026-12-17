"""Tests for player tokens and the secret that signs them."""

import secrets
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import ValidationError

from game_api.settings import LOCAL_SECRET, Settings
from game_api.tokens import TOKEN_LASTS, InvalidTokenError, PlayerIdentity, PlayerTokens

# Made up afresh for each run, so there is no secret in the repo.
SECRET = secrets.token_urlsafe(32)
ZOE = PlayerIdentity(game_id="game-1", player_id="p1")


def claims(**changes: object) -> dict[str, object]:
    """Write what a good token says, with changes.

    Args:
        **changes (object): Claims to replace, or to drop if None.

    Returns:
        dict[str, object]: The claims.
    """
    good = {
        "aud": "brainpint-player",
        "sub": "p1",
        "game": "game-1",
        "exp": datetime.now(UTC) + timedelta(hours=1),
    }
    return {name: value for name, value in {**good, **changes}.items() if value is not None}


def test_a_token_says_who_it_was_made_for() -> None:
    """What goes in comes out, for a day."""
    tokens = PlayerTokens(SECRET)
    made = datetime.now(UTC) - TOKEN_LASTS + timedelta(minutes=1)

    assert tokens.read(tokens.issue(ZOE, made)) == ZOE


def test_a_token_holds_nothing_personal() -> None:
    """Anyone can read a token, so this is all it may say."""
    token = PlayerTokens(SECRET).issue(ZOE, datetime.now(UTC))

    read = jwt.decode(token, options={"verify_signature": False})

    assert set(read) == {"aud", "sub", "game", "exp"}


@pytest.mark.parametrize(
    "token",
    [
        "",
        "nonsense",
        PlayerTokens(SECRET).issue(ZOE, datetime.now(UTC) - TOKEN_LASTS - timedelta(minutes=1)),
        PlayerTokens(SECRET + "x").issue(ZOE, datetime.now(UTC)),
        jwt.encode(claims(), "", algorithm="none"),
        jwt.encode(claims(aud="something-else"), SECRET),
        *(jwt.encode(claims(**{name: None}), SECRET) for name in ("aud", "sub", "game", "exp")),
    ],
    ids=[
        "empty",
        "nonsense",
        "expired",
        "forged",
        "unsigned",
        "for-something-else",
        "no-audience",
        "no-player",
        "no-game",
        "no-expiry",
    ],
)
def test_a_bad_token_is_refused(token: str) -> None:
    """Nobody can play as someone else.

    Args:
        token (str): A token we didn't make, or no longer accept.
    """
    with pytest.raises(InvalidTokenError):
        PlayerTokens(SECRET).read(token)


GOOD = {
    "BRAINPINT_ENV": "production",
    "REDIS_URL": "redis://redis.example.com:6379/0",
    "PLAYER_TOKEN_SECRET": SECRET,
}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("PLAYER_TOKEN_SECRET", ""),
        ("PLAYER_TOKEN_SECRET", "too-short"),
        ("PLAYER_TOKEN_SECRET", LOCAL_SECRET),
        ("REDIS_URL", ""),
    ],
)
def test_production_needs_its_own_secret_and_redis(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    """The local defaults are public, so production refuses them.

    Args:
        monkeypatch (pytest.MonkeyPatch): Sets the environment.
        name (str): The variable that is wrong.
        value (str): What it is set to.
    """
    for good_name, good_value in GOOD.items():
        monkeypatch.setenv(good_name, good_value)
    assert Settings().brainpint_env == "production"
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError, match=name) as error:
        Settings()

    assert SECRET not in str(error.value)
    assert not value or value not in str(error.value)


def test_the_secret_is_not_printed() -> None:
    """Settings often end up in logs."""
    assert LOCAL_SECRET not in repr(Settings())
