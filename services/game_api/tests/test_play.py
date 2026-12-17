"""Tests for looking at a game and answering, as a phone does."""

from datetime import datetime, timedelta

import anyio
import pytest
from fastapi import FastAPI
from game_stage import Phone, Stage, another_copy
from httpx import ASGITransport, AsyncClient, Response
from redis.asyncio import Redis

from brainpint_adapters.redis_game_runner import RedisGameRunner
from game_api.main import create_app
from game_api.settings import Settings
from game_api.tokens import PlayerIdentity, PlayerTokens
from game_core.events import AnswerSubmitted
from game_core.inputs import EndGame
from game_core.state import Phase

pytestmark = pytest.mark.anyio

# The test game's right answer is always "a".
RIGHT, WRONG = "a", "b"


def reason(response: Response) -> tuple[int, str]:
    """Pick out what went wrong.

    Args:
        response (Response): The answer.

    Returns:
        tuple[int, str]: The status and the reason.
    """
    return response.status_code, response.json()["reason"]


async def test_an_answer_counts_while_the_question_is_open(stage: Stage) -> None:
    """It is stored, announced and shown back, and it scores.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()
    zoe, sam = await stage.join("Zoë"), await stage.join("Sam")
    await stage.ask_first_question()

    response = await zoe.answer(RIGHT)

    assert response.status_code == 200
    assert response.json()["view"]["chosen_option_id"] == RIGHT
    submitted = (await stage.events())[-1]
    assert isinstance(submitted, AnswerSubmitted)
    assert submitted.question_id == "q1"
    await sam.answer(WRONG)
    await stage.wait(3)
    closed, missed = await zoe.view(), await sam.view()
    assert (closed["phase"], closed["correct"], closed["score"]) == ("question_closed", True, 1)
    assert closed["question"]["correct_option_id"] == RIGHT
    assert (missed["correct"], missed["score"], missed["rank"]) == (False, 0, 2)


async def test_the_last_answer_brings_the_end_forward(
    stage: Stage, app: FastAPI, settings: Settings
) -> None:
    """The game runner hears from the game API, not only from itself.

    Args:
        stage (Stage): Everything but the phones.
        app (FastAPI): The running app.
        settings (Settings): Has the key prefix.
    """
    await stage.open()
    zoe = await stage.join("Zoë")
    await stage.ask_first_question()
    runner = RedisGameRunner(app.state.redis, prefix=settings.redis_prefix)

    await zoe.answer(RIGHT)

    soon = stage.clock.now() + timedelta(seconds=3.01)
    assert await runner.pick_up(soon) == [stage.game_id]


async def test_an_answer_is_rejected_once_the_question_closes(stage: Stage) -> None:
    """Both just after time is up, and once the right answer shows.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()
    zoe = await stage.join("Zoë")
    await stage.ask_first_question()

    # The deadline has passed, but nothing has woken the game yet.
    stage.clock.move_to(stage.clock.now() + timedelta(seconds=20.1))
    assert (await stage.game()).phase is Phase.QUESTION_OPEN
    assert reason(await zoe.answer(RIGHT)) == (409, "too_late")

    await stage.wait(0)
    assert (await stage.game()).phase is Phase.QUESTION_CLOSED
    assert reason(await zoe.answer(RIGHT)) == (409, "wrong_phase")
    assert (await zoe.view())["score"] == 0


async def test_the_right_answer_is_secret_until_the_question_closes(stage: Stage) -> None:
    """A curious player can read everything their phone is sent.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()
    zoe = await stage.join("Zoë")
    await stage.ask_first_question()

    view = await zoe.view()

    assert view["question"]["prompt"]
    assert view["question"]["correct_option_id"] is None
    assert view["correct"] is None


async def test_a_phone_is_told_the_servers_time(stage: Stage) -> None:
    """It counts down from that, with the player's own extra time.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()
    zoe = await stage.join("Zoë", extra_time=100)
    await stage.ask_first_question()

    body = (await zoe.state()).json()

    now = stage.clock.now().isoformat().replace("+00:00", "Z")
    assert body["now"] == now
    left = datetime.fromisoformat(body["view"]["answer_by"]) - stage.clock.now()
    assert left.total_seconds() == 40


async def test_an_answer_can_be_changed_or_sent_again(stage: Stage) -> None:
    """The last choice counts, and a repeat changes nothing.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()
    zoe, _ = await stage.join("Zoë"), await stage.join("Sam")
    await stage.ask_first_question()
    await zoe.answer(WRONG)

    first, again = await zoe.answer(RIGHT), await zoe.answer(RIGHT)

    assert first.json() == again.json()
    assert again.json()["view"]["chosen_option_id"] == RIGHT
    assert len((await stage.game()).answers) == 1


async def test_answers_that_make_no_sense_are_refused(stage: Stage) -> None:
    """Each has its own reason.

    Args:
        stage (Stage): Everything but the phones.
    """
    await stage.open()
    zoe = await stage.join("Zoë")
    assert reason(await zoe.answer("a")) == (409, "wrong_phase")
    await stage.ask_first_question()

    assert reason(await zoe.answer("nothing")) == (422, "unknown_option")
    assert reason(await zoe.answer("a", question_id="q2")) == (409, "wrong_question")
    await stage.do(EndGame(at=stage.clock.now()))
    assert reason(await zoe.answer("a")) == (409, "game_over")


async def test_a_returning_player_keeps_their_place(stage: Stage, settings: Settings) -> None:
    """The token is all a phone needs, even if the app restarts.

    Args:
        stage (Stage): Everything but the phones.
        settings (Settings): The test's settings.
    """
    await stage.open()
    zoe = await stage.join("Zoë")
    await stage.ask_first_question()
    await zoe.answer(RIGHT)
    before = await zoe.view()

    async with another_copy(settings, stage.clock) as fresh:
        back = Phone(fresh, zoe.joined)
        assert await back.view() == before
        await stage.wait(3)
        after = await back.view()

    assert (after["nickname"], after["score"]) == ("Zoë", 1)
    assert len((await stage.game()).players) == 1


async def test_a_token_is_needed(stage: Stage, client: AsyncClient) -> None:
    """Without one that works, the phone must join.

    Args:
        stage (Stage): Everything but the phones.
        client (AsyncClient): The connection.
    """
    await stage.open()
    zoe = await stage.join("Zoë")

    assert reason(await client.get("/api/state")) == (401, "unknown_player")
    assert reason(await client.put("/api/answer", json={})) == (401, "unknown_player")
    zoe.token += "x"
    assert reason(await zoe.state()) == (401, "unknown_player")


async def test_a_token_for_a_game_that_has_gone(
    stage: Stage, app: FastAPI, settings: Settings
) -> None:
    """After a day the game is forgotten, and so is the player.

    Args:
        stage (Stage): Everything but the phones.
        app (FastAPI): The running app.
        settings (Settings): Has the key prefix.
    """
    await stage.open()
    zoe = await stage.join("Zoë")
    redis: Redis = app.state.redis
    await redis.delete(f"{settings.redis_prefix}:game:{stage.game_id}")

    assert reason(await zoe.state()) == (404, "game_not_found")
    assert reason(await zoe.answer("a")) == (404, "game_not_found")


async def test_a_player_no_longer_in_the_game(stage: Stage, settings: Settings) -> None:
    """A good token for someone the game doesn't know is refused.

    Args:
        stage (Stage): Everything but the phones.
        settings (Settings): Has the secret.
    """
    await stage.open()
    zoe = await stage.join("Zoë")
    tokens = PlayerTokens(settings.player_token_secret.get_secret_value())
    zoe.token = tokens.issue(PlayerIdentity(stage.game_id, "stranger"), stage.clock.now())

    assert reason(await zoe.state()) == (401, "unknown_player")


async def test_everyone_can_answer_at_the_same_moment(
    stage: Stage, settings: Settings, client: AsyncClient
) -> None:
    """No answer is lost or refused: 100 phones, 3 copies of the app.

    Args:
        stage (Stage): Everything but the phones.
        settings (Settings): The test's settings.
        client (AsyncClient): A connection to the first copy.
    """
    await stage.open(max_players=100)
    joined = [(await stage.join(f"Player {number}")).joined for number in range(100)]
    await stage.ask_first_question()
    statuses: list[int] = []

    async def tap(phone: Phone) -> None:
        """Answer from one phone.

        Args:
            phone (Phone): The phone.
        """
        statuses.append((await phone.answer(RIGHT)).status_code)

    async with (
        another_copy(settings, stage.clock) as second,
        another_copy(settings, stage.clock) as third,
        anyio.create_task_group() as group,
    ):
        for number, response in enumerate(joined):
            group.start_soon(tap, Phone((client, second, third)[number % 3], response))

    assert statuses == [200] * 100
    assert len((await stage.game()).answers) == 100


async def test_a_redis_that_is_down_asks_phones_to_try_again() -> None:
    """The phone shows its last view and asks again."""
    app = create_app(Settings(redis_url="redis://127.0.0.1:1/0", redis_timeout_seconds=0.5))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://test") as client,
    ):
        wanted = {"code": "BX4TK", "nickname": "Zoë", "join_key": "k" * 22}
        response = await client.post("/api/join", json=wanted)

    assert reason(response) == (503, "unavailable")
    assert response.headers["Retry-After"] == "1"
