"""Tests for joining a game."""

from typing import Any

import pytest
from fastapi import FastAPI
from game_stage import Stage
from httpx import AsyncClient
from redis.asyncio import Redis

from game_api.guesses import MAX_WRONG_CODES, WINDOW_SECONDS
from game_api.play import _player_id
from game_api.settings import Settings
from game_core.events import PlayerJoined
from game_core.inputs import EndGame

pytestmark = pytest.mark.anyio


async def test_joining_gives_a_token_and_a_view(stage: Stage) -> None:
    """The phone can show the lobby at once, without another request.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()

    zoe = await stage.join("  Zoë ", extra_time=50)

    assert zoe.joined.status_code == 201
    assert zoe.joined.headers["Cache-Control"] == "no-store"
    body = zoe.joined.json()
    assert (body["view"]["phase"], body["view"]["nickname"]) == ("lobby", "Zoë")
    assert await zoe.view() == body["view"]
    (player,) = (await stage.game()).players
    assert (player.nickname, player.time_allowance) == ("Zoë", 50)
    assert isinstance((await stage.events())[-1], PlayerJoined)


@pytest.mark.parametrize("typed", ["bx4tk", " BX4 TK "])
async def test_a_code_may_be_typed_loosely(stage: Stage, typed: str) -> None:
    """Small letters and spaces are what phones' keyboards produce.

    Args:
        stage (Stage): Everything but the phones.
        typed (str): What the player typed.
    """
    await stage.open()

    assert (await stage.join("Zoë", code=typed)).joined.status_code == 201


async def test_a_bad_code_finds_nothing(stage: Stage) -> None:
    """The player is told to check it.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()

    response = (await stage.join("Zoë", code="CCCCC")).joined

    assert response.status_code == 404
    assert response.json()["reason"] == "game_not_found"
    assert (await stage.game()).players == ()


async def test_a_nickname_is_used_once(stage: Stage) -> None:
    """Small and capital letters are the same name.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()
    await stage.join("Zoë")

    response = (await stage.join("ZOË")).joined

    assert (response.status_code, response.json()["reason"]) == (409, "nickname_taken")


async def test_joining_again_with_the_same_key_is_the_same_player(stage: Stage) -> None:
    """A phone that never heard back can simply ask again.

    It gets in even if the game has filled up or started since, and
    keeps the nickname it joined with.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open(max_players=2)
    key = "k" * 22
    lost = await stage.join("Zoë", join_key=key, extra_time=50)
    await stage.join("Sam")
    await stage.ask_first_question()
    await lost.answer("a")

    again = await stage.join("Zoe", join_key=key)

    assert again.joined.status_code == 201
    view = again.joined.json()["view"]
    assert (view["nickname"], view["chosen_option_id"]) == ("Zoë", "a")
    assert await again.view() == view
    zoe, sam = (await stage.game()).players
    assert (zoe.nickname, zoe.time_allowance, sam.nickname) == ("Zoë", 50, "Sam")
    assert key not in zoe.player_id


async def test_a_key_means_nothing_in_another_game() -> None:
    """The game is part of what makes the player's ID."""
    assert _player_id("game-1", "k" * 22) != _player_id("game-2", "k" * 22)


async def test_a_full_game_lets_nobody_else_in(stage: Stage) -> None:
    """The limit comes from the host's plan.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open(max_players=2)
    for nickname in ("Ann", "Bob"):
        assert (await stage.join(nickname)).joined.status_code == 201

    response = (await stage.join("Cat")).joined

    assert (response.status_code, response.json()["reason"]) == (409, "game_full")


async def test_a_finished_game_cannot_be_joined(stage: Stage) -> None:
    """Its code still leads to it for a day.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()
    await stage.do(EndGame(at=stage.clock.now()))

    response = (await stage.join("Zoë")).joined

    assert (response.status_code, response.json()["reason"]) == (409, "game_over")


async def test_a_bad_nickname_is_refused(stage: Stage) -> None:
    """The game core decides what a good one is.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()

    response = (await stage.join("x" * 21)).joined

    assert (response.status_code, response.json()["reason"]) == (422, "nickname_invalid")


@pytest.mark.parametrize(
    "wrong",
    [
        {"extra_time": 75},
        {"nickname": None},
        {"nickname": "x" * 201},
        {"code": "C" * 21},
        {"join_key": "guessable"},
        {"join_key": "k" * 65},
    ],
)
async def test_a_request_of_the_wrong_shape_is_refused(
    stage: Stage, wrong: dict[str, Any]
) -> None:
    """The answer names the field.

    Args:
        stage (Stage): Everything but the phones.
        wrong (dict[str, Any]): The bad field.
    """
    response = (await stage.join(**{"nickname": "Zoë", **wrong})).joined

    assert (response.status_code, response.json()["reason"]) == (422, "invalid_request")
    assert next(iter(wrong)) in response.json()["message"]


async def test_text_that_cannot_be_written_back_is_refused(client: AsyncClient) -> None:
    """Half a character is valid in JSON, but not in UTF-8.

    Args:
        client (AsyncClient): The connection.
    """
    body = f'{{"code": "BX4TK", "join_key": "{"k" * 22}", "nickname": "\\ud800"}}'

    response = await client.post(
        "/api/join", content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert "ud800" not in response.text


async def test_guessing_codes_is_stopped(stage: Stage, app: FastAPI, settings: Settings) -> None:
    """Wrong codes run out, and then even a right one must wait.

    Args:
        stage (Stage): Everything but the phones.
        app (FastAPI): The running app.
        settings (Settings): Has the key prefix.
    """
    await stage.open(max_players=MAX_WRONG_CODES + 2)
    # Good joins don't count, however many share an address.
    for number in range(MAX_WRONG_CODES + 1):
        assert (await stage.join(f"P{number}")).joined.status_code == 201
    for _ in range(MAX_WRONG_CODES):
        assert (await stage.join("Eve", code="CCCCC")).joined.status_code == 404

    response = (await stage.join("Eve")).joined

    assert (response.status_code, response.json()["reason"]) == (429, "too_many_wrong_codes")
    assert 1 <= int(response.headers["Retry-After"]) <= WINDOW_SECONDS
    # Redis forgets the address when the minute is up.
    redis: Redis = app.state.redis
    (key,) = [key async for key in redis.scan_iter(f"{settings.redis_prefix}:wrong-codes:*")]
    assert 0 < await redis.ttl(key) <= WINDOW_SECONDS
    await redis.delete(key)
    assert (await stage.join("Eve")).joined.status_code == 201
