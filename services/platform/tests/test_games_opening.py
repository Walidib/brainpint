"""Tests for opening a game: from a quiz to a lobby in Redis."""

from collections.abc import Callable
from typing import Any

import pytest
from pytest_django import DjangoAssertNumQueries, Settings
from redis import Redis
from redis.exceptions import RedisError

from brainpint_adapters.codec import decode_event
from brainpint_platform.accounts.models import User, Venue
from brainpint_platform.games import live, opening
from brainpint_platform.games.models import Game
from brainpint_platform.games.opening import (
    CODE_ALPHABET,
    QuizNotReadyError,
    new_code,
    open_game,
    problems,
)
from brainpint_platform.questions.models import Option, Question
from brainpint_platform.quizzes.models import Quiz, Round, RoundQuestion
from game_core.events import GameCreated
from game_core.ports import CodeTakenError
from game_core.snapshot import Pacing, QuestionKind
from game_core.state import GameState, Phase

pytestmark = pytest.mark.django_db

# The type of the `make_question` fixture in conftest.py.
type MakeQuestion = Callable[..., Question]


def live_game(game: Game) -> GameState:
    """Load a game from Redis.

    Args:
        game (Game): Its record.

    Returns:
        GameState: The game as it is now.
    """
    state = live.load(str(game.pk))
    assert state is not None
    return state


def test_opening_a_game_freezes_the_quiz(redis: Redis, ready_quiz: Quiz, host: User) -> None:
    """Redis gets a lobby with every question, in order.

    Args:
        redis (Redis): The test's corner of Redis.
        ready_quiz (Quiz): A quiz of two rounds.
        host (User): The host.
    """
    music_one = Question.objects.get(prompt="Music one")
    music_one.seconds = 45
    music_one.save()

    game = open_game(ready_quiz, host=host)

    state = live_game(game)
    snapshot = state.snapshot
    assert (state.phase, state.version, state.players) == (Phase.LOBBY, 0, ())
    assert (snapshot.game_id, snapshot.code) == (str(game.pk), game.code)
    assert (snapshot.settings.seconds_per_question, snapshot.settings.max_players) == (30, 10)
    assert snapshot.settings.pacing is Pacing.TIMED
    assert [(each.title, each.category) for each in snapshot.rounds] == [
        ("Mixed bag", "mixed"),
        ("Music", "music"),
    ]
    prompts = [[each.prompt for each in round_.questions] for round_ in snapshot.rounds]
    assert prompts == [["Mixed one", "Mixed two"], ["Music one"]]
    frozen = snapshot.rounds[1].questions[0]
    assert (frozen.question_id, frozen.seconds) == (str(music_one.pk), 45)
    assert [(option.option_id, option.text) for option in frozen.options] == [
        ("1", "Yes"),
        ("2", "Something else"),
    ]
    assert frozen.correct_option_id == "1"


def test_the_right_answer_need_not_come_first(
    redis: Redis, quiz: Quiz, host: User, make_question: MakeQuestion
) -> None:
    """A true or false question keeps its kind and its right option.

    Args:
        redis (Redis): The test's corner of Redis.
        quiz (Quiz): A quiz with one empty round.
        host (User): The host.
        make_question (MakeQuestion): Makes published questions.
    """
    question = make_question("The moon is made of cheese.")
    question.kind = Question.Kind.TRUE_FALSE
    question.save()
    question.options.all().delete()
    Option.objects.create(question=question, position=2, text="False", is_correct=True)
    Option.objects.create(question=question, position=1, text="True")
    RoundQuestion.objects.create(round=quiz.rounds.get(), question=question, position=1)

    frozen = live_game(open_game(quiz, host=host)).snapshot.rounds[0].questions[0]

    assert frozen.kind is QuestionKind.TRUE_FALSE
    assert [option.text for option in frozen.options] == ["True", "False"]
    assert frozen.correct_option_id == "2"


def test_opening_a_game_keeps_a_record(redis: Redis, ready_quiz: Quiz, host: User) -> None:
    """The record outlives the game in Redis, and the quiz.

    Args:
        redis (Redis): The test's corner of Redis.
        ready_quiz (Quiz): A quiz of two rounds.
        host (User): The host.
    """
    venue = Venue.objects.create(organisation=ready_quiz.organisation, name="The Snug")

    game = open_game(ready_quiz, host=host, venue=venue)
    game.refresh_from_db()
    assert (game.quiz, game.venue) == (ready_quiz, venue)
    ready_quiz.delete()
    venue.delete()

    game.refresh_from_db()
    assert (game.title, game.created_by, game.organisation) == (
        "Friday quiz",
        host,
        host.organisation,
    )
    assert (game.quiz, game.venue) == (None, None)
    assert str(game) == f"Friday quiz ({game.code})"


def test_opening_a_game_announces_it(
    redis: Redis, settings: Settings, ready_quiz: Quiz, host: User
) -> None:
    """The game runner will hear about it from the stream.

    Args:
        redis (Redis): The test's corner of Redis.
        settings (Settings): Has the test's key prefix.
        ready_quiz (Quiz): A quiz of two rounds.
        host (User): The host.
    """
    game = open_game(ready_quiz, host=host)

    entries: list[Any] = redis.xrange(f"{settings.REDIS_PREFIX}:events")  # type: ignore[assignment]
    (event,) = [decode_event(fields[b"event"]) for _, fields in entries]
    assert isinstance(event, GameCreated)
    assert (event.game_id, event.snapshot) == (str(game.pk), live_game(game).snapshot)


def test_editing_the_quiz_does_not_change_an_open_game(
    redis: Redis, ready_quiz: Quiz, host: User
) -> None:
    """The game has its own copy.

    Args:
        redis (Redis): The test's corner of Redis.
        ready_quiz (Quiz): A quiz of two rounds.
        host (User): The host.
    """
    game = open_game(ready_quiz, host=host)
    before = live_game(game)

    Question.objects.update(prompt="Changed")
    ready_quiz.rounds.all().delete()

    assert live_game(game) == before


def test_a_quiz_that_is_ready_has_no_problems(ready_quiz: Quiz) -> None:
    """Nothing stops it being played.

    Args:
        ready_quiz (Quiz): A quiz of two rounds.
    """
    assert problems(ready_quiz) == []


def test_every_problem_is_listed_and_no_game_is_opened(ready_quiz: Quiz, host: User) -> None:
    """The host can fix them all in one go.

    Args:
        ready_quiz (Quiz): A quiz of two rounds.
        host (User): The host.
    """
    Round.objects.create(quiz=ready_quiz, position=3, title="Finale")
    music = ready_quiz.rounds.get(position=2)
    RoundQuestion.objects.create(
        round=music, question=Question.objects.get(prompt="Mixed one"), position=2
    )
    Question.objects.get(prompt="Mixed two").return_to_draft()

    with pytest.raises(QuizNotReadyError) as error:
        open_game(ready_quiz, host=host)

    assert error.value.problems == [
        "Round 3 (Finale) has no questions. Add some, or remove the round.",
        "“Mixed two” is no longer published. Replace it.",
        "“Mixed one” is in more than one round. Keep it in one.",
    ]
    assert problems(ready_quiz) == error.value.problems
    assert not Game.objects.exists()


def test_a_bigger_quiz_takes_no_more_queries(
    ready_quiz: Quiz,
    make_question: MakeQuestion,
    django_assert_num_queries: DjangoAssertNumQueries,
) -> None:
    """Rounds, places, questions and options: one query for each.

    Args:
        ready_quiz (Quiz): A quiz of two rounds.
        make_question (MakeQuestion): Makes published questions.
        django_assert_num_queries (DjangoAssertNumQueries): Counts the
            queries.
    """
    for position in range(3, 6):
        round_ = Round.objects.create(quiz=ready_quiz, position=position)
        for place in (1, 2):
            question = make_question(f"Round {position}, question {place}")
            RoundQuestion.objects.create(round=round_, question=question, position=place)

    with django_assert_num_queries(4):
        assert problems(ready_quiz) == []


def test_a_code_in_use_is_not_given_out_again(
    redis: Redis, ready_quiz: Quiz, host: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another is tried, and only the game that worked is recorded.

    Args:
        redis (Redis): The test's corner of Redis.
        ready_quiz (Quiz): A quiz of two rounds.
        host (User): The host.
        monkeypatch (pytest.MonkeyPatch): Chooses the codes.
    """
    codes = iter(["CCCCC", "CCCCC", "DDDDD"])
    monkeypatch.setattr(opening, "new_code", lambda: next(codes))

    first, second = open_game(ready_quiz, host=host), open_game(ready_quiz, host=host)

    assert (first.code, second.code) == ("CCCCC", "DDDDD")
    assert live_game(second).snapshot.code == "DDDDD"
    assert Game.objects.count() == 2


def test_it_gives_up_if_every_code_is_in_use(
    redis: Redis, ready_quiz: Quiz, host: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Better an error than trying for ever.

    Args:
        redis (Redis): The test's corner of Redis.
        ready_quiz (Quiz): A quiz of two rounds.
        host (User): The host.
        monkeypatch (pytest.MonkeyPatch): Always gives the same code.
    """
    monkeypatch.setattr(opening, "new_code", lambda: "CCCCC")
    open_game(ready_quiz, host=host)

    with pytest.raises(CodeTakenError):
        open_game(ready_quiz, host=host)

    assert Game.objects.count() == 1


def test_no_record_is_kept_if_redis_is_down(
    ready_quiz: Quiz, host: User, settings: Settings
) -> None:
    """Otherwise the host would see a game nobody could join.

    Args:
        ready_quiz (Quiz): A quiz of two rounds.
        host (User): The host.
        settings (Settings): Points at a Redis that isn't there.
    """
    settings.REDIS_URL = "redis://127.0.0.1:1/0"

    with pytest.raises(RedisError):
        open_game(ready_quiz, host=host)

    assert not Game.objects.exists()


def test_codes_are_easy_to_read_out() -> None:
    """Five characters, none of them a vowel or a look-alike."""
    codes = {new_code() for _ in range(200)}

    assert len(codes) > 190
    assert {len(code) for code in codes} == {5}
    assert set("".join(codes)) <= set(CODE_ALPHABET)
    assert not set(CODE_ALPHABET) & set("AEIOU01L2Z5S6G8B")


def test_a_game_that_has_expired_is_none(redis: Redis) -> None:
    """A day after it ends, Redis has forgotten it.

    Args:
        redis (Redis): The test's corner of Redis.
    """
    assert live.load("gone") is None
