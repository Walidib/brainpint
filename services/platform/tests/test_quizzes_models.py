"""Tests for the quiz models: their database rules and helpers."""

from collections.abc import Callable

import pytest
from django.db import IntegrityError, connection
from django.db.models import ProtectedError

from brainpint_platform.accounts.models import Organisation
from brainpint_platform.questions.models import Category, Question
from brainpint_platform.quizzes.models import Quiz, Round, RoundQuestion

pytestmark = pytest.mark.django_db

# The type of the `make_question` fixture in conftest.py.
type MakeQuestion = Callable[..., Question]


def check_deferred_constraints() -> None:
    """Make PostgreSQL check deferred constraints now, not at commit.

    Tests are rolled back, never committed, so without this a deferred
    constraint would never be checked.
    """
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")


@pytest.mark.parametrize("seconds", [9, 121])
def test_seconds_per_question_must_be_10_to_120(organisation: Organisation, seconds: int) -> None:
    """The database refuses times outside the game core's range.

    Args:
        organisation (Organisation): The quiz's owner.
        seconds (int): A time just outside the range.
    """
    with pytest.raises(IntegrityError):
        Quiz.objects.create(organisation=organisation, title="Q", seconds_per_question=seconds)


def test_two_rounds_cannot_keep_the_same_position(quiz: Quiz) -> None:
    """A repeated round position is refused when the transaction ends.

    Args:
        quiz (Quiz): A quiz with a round at position 1.
    """
    Round.objects.create(quiz=quiz, position=1)

    with pytest.raises(IntegrityError):
        check_deferred_constraints()


def test_a_question_appears_at_most_once_in_a_round(
    quiz: Quiz, make_question: MakeQuestion
) -> None:
    """The same question can't be added to a round twice.

    Args:
        quiz (Quiz): A quiz with one round.
        make_question (MakeQuestion): Makes published questions.
    """
    round_ = quiz.rounds.get()
    question = make_question("Q?")
    RoundQuestion.objects.create(round=round_, question=question, position=1)

    with pytest.raises(IntegrityError):
        RoundQuestion.objects.create(round=round_, question=question, position=2)


def test_a_category_used_by_a_round_cannot_be_deleted(quiz: Quiz, music: Category) -> None:
    """Rounds protect their category.

    Args:
        quiz (Quiz): A quiz with one round.
        music (Category): The category given to the round.
    """
    quiz.rounds.update(category=music)

    with pytest.raises(ProtectedError):
        music.delete()


def test_deleting_a_question_takes_it_out_of_quizzes(
    quiz: Quiz, make_question: MakeQuestion
) -> None:
    """A deleted question (for example with its pack) leaves the round.

    Args:
        quiz (Quiz): A quiz with one round.
        make_question (MakeQuestion): Makes published questions.
    """
    question = make_question("Q?")
    RoundQuestion.objects.create(round=quiz.rounds.get(), question=question, position=1)

    question.delete()

    assert not RoundQuestion.objects.exists()


def test_a_round_is_shown_by_its_title_category_or_mixed_bag(quiz: Quiz, music: Category) -> None:
    """The title wins, then the category's name, then "Mixed bag".

    Args:
        quiz (Quiz): A quiz with one mixed round.
        music (Category): A category.
    """
    round_ = quiz.rounds.get()
    assert str(round_) == "Mixed bag"

    round_.category = music
    assert str(round_) == "Music"

    round_.title = "Sounds of the 90s"
    assert str(round_) == "Sounds of the 90s"


def test_quizzes_and_entries_show_as_text(quiz: Quiz, make_question: MakeQuestion) -> None:
    """A quiz shows its title; an entry its position and question.

    Args:
        quiz (Quiz): "Friday quiz".
        make_question (MakeQuestion): Makes published questions.
    """
    entry = RoundQuestion.objects.create(
        round=quiz.rounds.get(), question=make_question("Who sang Purple Rain?"), position=3
    )

    assert str(quiz) == "Friday quiz"
    assert str(entry) == "3. Who sang Purple Rain?"


def test_renumbering_closes_gaps_in_rounds_and_questions(
    quiz: Quiz, make_question: MakeQuestion
) -> None:
    """Positions 1, 3, 5 become 1, 2, 3, keeping their order.

    Args:
        quiz (Quiz): A quiz with a round at position 1.
        make_question (MakeQuestion): Makes published questions.
    """
    first = quiz.rounds.get()
    Round.objects.create(quiz=quiz, position=3, title="Third")
    Round.objects.create(quiz=quiz, position=5, title="Fifth")
    for position in (1, 4, 9):
        RoundQuestion.objects.create(
            round=first, question=make_question(f"Q{position}"), position=position
        )

    quiz.renumber_rounds()
    first.renumber_questions()
    check_deferred_constraints()

    assert [(r.position, str(r)) for r in quiz.rounds.all()] == [
        (1, "Mixed bag"),
        (2, "Third"),
        (3, "Fifth"),
    ]
    assert [e.question.prompt for e in first.round_questions.all()] == ["Q1", "Q4", "Q9"]
    assert [e.position for e in first.round_questions.all()] == [1, 2, 3]
