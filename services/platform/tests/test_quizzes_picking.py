"""Tests for the rules about which questions a round may hold.

These call `quizzes.picking` directly; the view tests check the same
rules are applied through the pages.
"""

from collections.abc import Callable

import pytest
from django.core.exceptions import ValidationError

from brainpint_platform.accounts.models import Organisation
from brainpint_platform.questions.models import Category, Pack, Question
from brainpint_platform.quizzes.models import MAX_QUESTIONS_PER_ROUND, Quiz, Round
from brainpint_platform.quizzes.picking import (
    RESULTS_SHOWN,
    add_question,
    build_picker,
    candidate_questions,
    fill_round,
    remove_question,
    usable_packs,
)

pytestmark = pytest.mark.django_db

# The type of the `make_question` fixture in conftest.py.
type MakeQuestion = Callable[..., Question]


@pytest.fixture
def round_(quiz: Quiz) -> Round:
    """Return the quiz's one round, a mixed bag.

    Args:
        quiz (Quiz): The Red Lion's quiz.

    Returns:
        Round: Its first round.
    """
    return quiz.rounds.get()


def prompts(round_: Round) -> list[str]:
    """List a round's questions in order.

    Args:
        round_ (Round): The round.

    Returns:
        list[str]: Their prompts.
    """
    return [entry.question.prompt for entry in round_.round_questions.all()]


def test_only_usable_questions_of_the_rounds_category_are_candidates(
    round_: Round,
    organisation: Organisation,
    make_question: MakeQuestion,
    music: Category,
    film: Category,
) -> None:
    """Drafts, other organisations' and other categories' are left out.

    Args:
        round_ (Round): A round, then set to Music.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
        music (Category): The round's category.
        film (Category): Another category.
    """
    own = Pack.objects.create(title="Ours", organisation=organisation)
    theirs = Pack.objects.create(
        title="Theirs", organisation=Organisation.objects.create(name="The Crown")
    )
    curated = make_question("Curated music")
    ours = make_question("Our music", pack=own)
    make_question("Their music", pack=theirs)
    make_question("Draft music", status=Question.Status.DRAFT)
    film_question = make_question("Curated film", category=film)

    assert set(candidate_questions(round_, organisation)) == {curated, ours, film_question}

    round_.category = music
    round_.save()

    assert set(candidate_questions(round_, organisation)) == {curated, ours}


def test_a_question_already_in_the_quiz_is_not_a_candidate_for_any_round(
    quiz: Quiz, round_: Round, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """Once in round 1, a question isn't offered for round 2.

    Args:
        quiz (Quiz): The quiz.
        round_ (Round): Its first round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    question = make_question("Q?")
    second = Round.objects.create(quiz=quiz, position=2)
    add_question(round_, organisation, question.pk)

    assert not candidate_questions(second, organisation).exists()


def test_search_matches_prompts_and_answers_once_each(
    round_: Round, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """A question matching in two options is still listed once.

    Args:
        round_ (Round): A mixed round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    by_answer = make_question("Who wrote Wonderwall?", answer="Noel Gallagher")
    by_answer.options.filter(is_correct=False).update(text="Liam Gallagher")
    by_prompt = make_question("Name a Gallagher brother")
    make_question("Who sang Purple Rain?")

    found = list(candidate_questions(round_, organisation, search="gallagher"))

    assert sorted(question.pk for question in found) == sorted([by_answer.pk, by_prompt.pk])


def test_the_pack_filter_and_pack_list_cover_curated_and_own_packs(
    round_: Round, organisation: Organisation, make_question: MakeQuestion, curated_pack: Pack
) -> None:
    """The pack list has curated and own packs; the filter narrows.

    Args:
        round_ (Round): A mixed round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
        curated_pack (Pack): Nineties Pop, curated.
    """
    own = Pack.objects.create(title="A pub pack", organisation=organisation)
    Pack.objects.create(title="Their pack", organisation=Organisation.objects.create(name="X"))
    ours = make_question("Ours", pack=own)
    make_question("Curated")

    assert list(usable_packs(organisation)) == [own, curated_pack]
    assert list(candidate_questions(round_, organisation, pack_id=own.pk)) == [ours]


def test_the_picker_shows_a_page_of_results_and_says_if_there_are_more(
    round_: Round, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """One more question than fits makes `more` true.

    Args:
        round_ (Round): A mixed round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    for number in range(RESULTS_SHOWN + 1):
        make_question(f"Question {number:02}")

    picker = build_picker(round_, organisation)

    assert len(picker.results) == RESULTS_SHOWN
    assert picker.more


def test_adding_puts_the_question_at_the_end(
    round_: Round, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """Questions go in the order they are added.

    Args:
        round_ (Round): A mixed round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    for prompt in ("First", "Second"):
        add_question(round_, organisation, make_question(prompt).pk)

    assert prompts(round_) == ["First", "Second"]
    assert [entry.position for entry in round_.round_questions.all()] == [1, 2]


@pytest.mark.parametrize("kind", ["draft", "another organisation's", "missing"])
def test_a_question_that_isnt_a_candidate_cannot_be_added(
    round_: Round, organisation: Organisation, make_question: MakeQuestion, kind: str
) -> None:
    """An ID forged into the page is refused.

    Args:
        round_ (Round): A mixed round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
        kind (str): Which kind of question to try.
    """
    if kind == "draft":
        question_id = make_question("Draft", status=Question.Status.DRAFT).pk
    elif kind == "missing":
        question_id = 999_999
    else:
        theirs = Pack.objects.create(title="T", organisation=Organisation.objects.create(name="X"))
        question_id = make_question("Theirs", pack=theirs).pk

    with pytest.raises(ValidationError) as error:
        add_question(round_, organisation, question_id)

    assert error.value.code == "not_allowed"
    assert prompts(round_) == []


def test_a_full_round_takes_no_more_questions(
    round_: Round, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """The 21st question is refused.

    Args:
        round_ (Round): A mixed round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    for number in range(MAX_QUESTIONS_PER_ROUND + 1):
        make_question(f"Q{number}")
    assert fill_round(round_, organisation, MAX_QUESTIONS_PER_ROUND) == MAX_QUESTIONS_PER_ROUND
    spare = candidate_questions(round_, organisation).get()

    with pytest.raises(ValidationError) as error:
        add_question(round_, organisation, spare.pk)

    assert error.value.code == "round_full"


def test_fill_tops_up_to_the_number_asked_from_the_candidates(
    round_: Round, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """Filling to 3 adds 2 to a round of 1, then adds none.

    Args:
        round_ (Round): A mixed round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    add_question(round_, organisation, make_question("Already in").pk)
    for number in range(5):
        make_question(f"Spare {number}")

    assert fill_round(round_, organisation, up_to=3) == 2
    assert fill_round(round_, organisation, up_to=3) == 0
    assert len(prompts(round_)) == 3
    assert prompts(round_)[0] == "Already in"
    assert [entry.position for entry in round_.round_questions.all()] == [1, 2, 3]


def test_fill_adds_what_it_can_and_never_more_than_a_round_holds(
    round_: Round, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """With 2 candidates, asking for 50 adds 2.

    Args:
        round_ (Round): A mixed round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    make_question("One")
    make_question("Two")

    assert fill_round(round_, organisation, up_to=50) == 2
    assert fill_round(round_, organisation, up_to=50) == 0


def test_removing_a_question_closes_the_gap(
    round_: Round, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """Removing the middle question renumbers the rest.

    Args:
        round_ (Round): A mixed round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    for prompt in ("A", "B", "C"):
        add_question(round_, organisation, make_question(prompt).pk)
    middle = round_.round_questions.get(position=2)

    assert remove_question(round_, middle.pk)
    assert not remove_question(round_, middle.pk)

    assert prompts(round_) == ["A", "C"]
    assert [entry.position for entry in round_.round_questions.all()] == [1, 2]
