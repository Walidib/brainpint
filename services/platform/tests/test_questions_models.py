"""Tests for the question bank models, workflow and `usable_by`.

The database rules are tested by breaking them and expecting
PostgreSQL to refuse; the workflow by moving questions through it; and
`usable_by` because it is the gate that keeps drafts and other
organisations' questions out of quizzes.
"""

from typing import Any

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.db.models import ProtectedError
from django.utils import timezone

from brainpint_platform.accounts.models import Organisation
from brainpint_platform.questions.models import Category, Option, Pack, Question, Tag

pytestmark = pytest.mark.django_db


def check_deferred_constraints() -> None:
    """Make PostgreSQL check deferred constraints now.

    Tests run inside a transaction that is rolled back, never
    committed, so constraints deferred to the commit would never be
    checked without this.
    """
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")


@pytest.mark.parametrize(
    "fields",
    [
        {"kind": "essay"},
        {"source": "wikipedia"},
        {"status": "approved"},
        {"seconds": 9},
        {"seconds": 121},
        {"status": "published"},
        {"status": "draft", "published_at": timezone.now()},
    ],
    ids=[
        "kind",
        "source",
        "status",
        "seconds-too-few",
        "seconds-too-many",
        "published-without-date",
        "draft-with-date",
    ],
)
def test_the_database_refuses_an_invalid_question(
    curated_pack: Pack, music: Category, fields: dict[str, Any]
) -> None:
    """Each CHECK constraint on questions refuses a bad row.

    Args:
        curated_pack (Pack): The pack.
        music (Category): The category.
        fields (dict[str, Any]): The fields that break one rule.
    """
    with pytest.raises(IntegrityError):
        Question.objects.create(
            pack=curated_pack, category=music, prompt="Q?", **{"source": "curated", **fields}
        )


def test_seconds_may_be_left_empty_or_set_within_range(
    curated_pack: Pack, music: Category
) -> None:
    """Empty, 10 and 120 seconds are all accepted.

    Args:
        curated_pack (Pack): The pack.
        music (Category): The category.
    """
    for seconds in (None, 10, 120):
        Question.objects.create(
            pack=curated_pack, category=music, source="curated", prompt="Q?", seconds=seconds
        )

    assert Question.objects.count() == 3


def test_an_option_position_must_be_1_to_4(question: Question) -> None:
    """A fifth position is refused.

    Args:
        question (Question): A question with three options.
    """
    with pytest.raises(IntegrityError):
        Option.objects.create(question=question, position=5, text="Suede")


def test_a_question_can_have_only_one_correct_option(question: Question) -> None:
    """A second correct option is refused straight away.

    Args:
        question (Question): A question whose first option is correct.
    """
    with pytest.raises(IntegrityError):
        Option.objects.create(question=question, position=4, text="Suede", is_correct=True)


def test_two_options_cannot_keep_the_same_position(question: Question) -> None:
    """A repeated position is refused when the transaction ends.

    Args:
        question (Question): A question with options at 1, 2 and 3.
    """
    Option.objects.create(question=question, position=3, text="Suede")

    with pytest.raises(IntegrityError):
        check_deferred_constraints()


def test_two_options_can_swap_positions(question: Question) -> None:
    """Swapping is allowed, since positions are checked at the end.

    Args:
        question (Question): A question with options at 1, 2 and 3.
    """
    first, second, _ = question.options.all()
    Option.objects.filter(pk=first.pk).update(position=2)
    Option.objects.filter(pk=second.pk).update(position=1)

    check_deferred_constraints()

    assert [option.text for option in question.options.all()] == ["Blur", "Oasis", "Pulp"]


def test_tag_names_are_unique_without_regard_to_case(db: None) -> None:
    """A tag called "beatles" is refused when "Beatles" exists.

    Args:
        db (None): Database access.
    """
    Tag.objects.create(name="Beatles")

    with pytest.raises(IntegrityError):
        Tag.objects.create(name="beatles")


def test_a_category_in_use_cannot_be_deleted(question: Question, music: Category) -> None:
    """Deleting a category that questions use is refused.

    Args:
        question (Question): A question in Music.
        music (Category): The Music category.
    """
    with pytest.raises(ProtectedError):
        music.delete()


def test_deleting_an_organisation_deletes_its_packs_and_questions(
    organisation: Organisation, music: Category
) -> None:
    """An organisation's private packs go with it.

    Args:
        organisation (Organisation): The Red Lion.
        music (Category): The category.
    """
    pack = Pack.objects.create(title="Pub favourites", organisation=organisation)
    Question.objects.create(pack=pack, category=music, source="host", prompt="Q?")

    organisation.delete()

    assert not Pack.objects.exists()
    assert not Question.objects.exists()


def test_a_pack_without_an_organisation_is_curated(
    curated_pack: Pack, organisation: Organisation
) -> None:
    """`is_curated` is True only for packs with no organisation.

    Args:
        curated_pack (Pack): A curated pack.
        organisation (Organisation): The Red Lion.
    """
    own_pack = Pack.objects.create(title="Pub favourites", organisation=organisation)

    assert curated_pack.is_curated
    assert not own_pack.is_curated


def test_models_show_as_their_names(question: Question) -> None:
    """Categories, tags, packs and options show their names.

    Args:
        question (Question): A question in Music, in Nineties Pop.
    """
    tag = Tag.objects.create(name="Britpop")

    assert str(question.category) == "Music"
    assert str(tag) == "Britpop"
    assert str(question.pack) == "Nineties Pop"
    assert str(question.options.first()) == "Oasis"
    assert str(question) == "Which band released Wonderwall in 1995?"


def test_a_long_prompt_is_shortened_when_shown(question: Question) -> None:
    """A question shows as its first 60 characters at most.

    Args:
        question (Question): A question.
    """
    question.prompt = "x" * 61

    assert str(question) == "x" * 59 + "\N{HORIZONTAL ELLIPSIS}"


def test_a_complete_question_has_no_problems(question: Question) -> None:
    """The fixture question is ready for review.

    Args:
        question (Question): A complete question.
    """
    assert question.problems() == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ("blank_prompt", "Write the question."),
        ("one_option", "A multiple choice question needs 2 to 4 options."),
        ("blank_option", "Every option needs some text."),
        ("duplicate_option", "Two options say the same thing."),
        ("no_correct", "Mark exactly one option as correct."),
        ("true_false_wrong_texts", "A true or false question needs the options True and False."),
    ],
)
def test_problems_explain_what_is_missing(question: Question, change: str, problem: str) -> None:
    """Each rule that spans several options has its own sentence.

    Args:
        question (Question): A complete question, then broken.
        change (str): How to break it.
        problem (str): The sentence expected in `problems()`.
    """
    options = list(question.options.all())
    if change == "blank_prompt":
        question.prompt = "  "
    elif change == "one_option":
        Option.objects.filter(pk__in=[options[1].pk, options[2].pk]).delete()
    elif change == "blank_option":
        Option.objects.filter(pk=options[1].pk).update(text=" ")
    elif change == "duplicate_option":
        Option.objects.filter(pk=options[1].pk).update(text="OASIS")
    elif change == "no_correct":
        Option.objects.filter(pk=options[0].pk).update(is_correct=False)
    else:
        question.kind = Question.Kind.TRUE_FALSE

    assert problem in question.problems()


def test_a_true_or_false_question_with_true_and_false_has_no_problems(
    curated_pack: Pack, music: Category
) -> None:
    """True and False, one of them correct, is a complete question.

    Args:
        curated_pack (Pack): The pack.
        music (Category): The category.
    """
    question = Question.objects.create(
        pack=curated_pack, category=music, source="curated", kind="true_false", prompt="Q?"
    )
    Option.objects.create(question=question, position=1, text="True", is_correct=True)
    Option.objects.create(question=question, position=2, text="False")

    assert question.problems() == []


def test_a_question_moves_from_draft_to_review_to_published(question: Question) -> None:
    """Submitting then publishing sets the status and the date.

    Args:
        question (Question): A complete draft.
    """
    question.submit_for_review()
    assert question.status == Question.Status.REVIEW
    assert question.published_at is None

    question.publish()

    question.refresh_from_db()
    assert question.status == Question.Status.PUBLISHED
    assert question.published_at is not None


def test_returning_to_draft_clears_the_publication_date(question: Question) -> None:
    """A published question sent back to draft loses its date.

    Args:
        question (Question): A complete draft.
    """
    question.submit_for_review()
    question.publish()

    question.return_to_draft()

    assert question.status == Question.Status.DRAFT
    assert question.published_at is None


def test_a_question_with_problems_cannot_go_for_review(question: Question) -> None:
    """Submitting an incomplete draft is refused, listing the problems.

    Args:
        question (Question): A draft, then left without a correct
            option.
    """
    question.options.update(is_correct=False)

    with pytest.raises(ValidationError) as error:
        question.submit_for_review()

    assert [item.code for item in error.value.error_list] == ["question_has_problems"]
    assert error.value.messages == ["Mark exactly one option as correct."]
    question.refresh_from_db()
    assert question.status == Question.Status.DRAFT


@pytest.mark.parametrize(
    ("step", "status"),
    [
        ("publish", Question.Status.DRAFT),
        ("submit_for_review", Question.Status.REVIEW),
        ("return_to_draft", Question.Status.DRAFT),
    ],
)
def test_a_question_cannot_skip_or_repeat_a_step(
    question: Question, step: str, status: Question.Status
) -> None:
    """Moves that the workflow doesn't allow are refused.

    Args:
        question (Question): A complete question.
        step (str): The method to call.
        status (Question.Status): The status the question is in.
    """
    if status == Question.Status.REVIEW:
        question.submit_for_review()

    with pytest.raises(ValidationError) as error:
        getattr(question, step)()

    assert error.value.code == "invalid_status_change"
    assert question.status == status


def test_only_the_first_of_two_reviewers_acting_at_once_succeeds(question: Question) -> None:
    """A reviewer working from an out-of-date page is refused.

    Two copies of the same row stand for two reviewers' pages. One
    returns the question to draft; the other, still showing it in
    review, then tries to publish it.

    Args:
        question (Question): A complete draft.
    """
    question.submit_for_review()
    first_reviewer = Question.objects.get(pk=question.pk)
    second_reviewer = Question.objects.get(pk=question.pk)

    first_reviewer.return_to_draft()
    with pytest.raises(ValidationError):
        second_reviewer.publish()

    assert second_reviewer.status == Question.Status.DRAFT


def test_only_published_curated_or_own_questions_are_usable(
    question: Question, organisation: Organisation, music: Category
) -> None:
    """`usable_by` hides drafts and other organisations' questions.

    Args:
        question (Question): A curated draft.
        organisation (Organisation): The Red Lion, building a quiz.
        music (Category): The category.
    """
    now = timezone.now()
    own = Pack.objects.create(title="Pub favourites", organisation=organisation)
    other = Pack.objects.create(
        title="Rival favourites", organisation=Organisation.objects.create(name="The Crown")
    )
    own_published = Question.objects.create(
        pack=own,
        category=music,
        source="host",
        prompt="Ours",
        status="published",
        published_at=now,
    )
    Question.objects.create(pack=own, category=music, source="host", prompt="Our draft")
    Question.objects.create(
        pack=other,
        category=music,
        source="host",
        prompt="Theirs",
        status="published",
        published_at=now,
    )

    assert set(Question.objects.usable_by(organisation)) == {own_published}

    question.submit_for_review()
    question.publish()

    assert set(Question.objects.usable_by(organisation)) == {own_published, question}
