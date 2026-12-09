"""Tests for importing curated packs, and for the credits page.

Most tests import a small snapshot written to a temporary folder; one
imports the real snapshot in the repo, to prove it imports cleanly.
"""

import io
import json
from pathlib import Path
from typing import Any

import pytest
from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.test import Client
from pytest_django.asserts import assertContains

from brainpint_platform.accounts.models import Organisation
from brainpint_platform.questions import curated, opentdb
from brainpint_platform.questions.models import Category, Pack, Question

pytestmark = pytest.mark.django_db


@pytest.fixture
def categories(db: None) -> dict[str, Category]:
    """Make sure our four categories exist.

    The seed migration adds them, but tests that use
    `transactional_db` empty every table afterwards.

    Args:
        db (None): Database access.

    Returns:
        dict[str, Category]: Each category, by slug.
    """
    return {
        slug: Category.objects.get_or_create(slug=slug, defaults={"name": slug.title()})[0]
        for slug in ("sports", "culture", "music", "film")
    }


def multiple(question: str, right: str = "Right", *wrong: str) -> dict[str, Any]:
    """Build a multiple choice question as the snapshot stores it.

    Args:
        question (str): The question text.
        right (str): The right answer.
        *wrong (str): The wrong answers; three by default.

    Returns:
        dict[str, Any]: The question.
    """
    return {
        "type": "multiple",
        "difficulty": "easy",
        "question": question,
        "correct_answer": right,
        "incorrect_answers": list(wrong or ("Wrong 1", "Wrong 2", "Wrong 3")),
    }


def true_false(question: str, answer: str = "False") -> dict[str, Any]:
    """Build a true or false question as the snapshot stores it.

    Args:
        question (str): The statement.
        answer (str): "True" or "False".

    Returns:
        dict[str, Any]: The question.
    """
    other = "True" if answer == "False" else "False"
    return {
        "type": "boolean",
        "difficulty": "easy",
        "question": question,
        "correct_answer": answer,
        "incorrect_answers": [other],
    }


@pytest.fixture
def snapshot(tmp_path: Path) -> Path:
    """Write a small snapshot: two questions per file.

    Books and art share one question, as the real snapshot does.

    Args:
        tmp_path (Path): A temporary folder.

    Returns:
        Path: The folder of snapshot files.
    """
    files = {
        "sports": [multiple("Who won?"), true_false("Rugby has 11 players.")],
        "music": [multiple("Who sang it?"), multiple("Which band?")],
        "film": [multiple("Who directed it?"), multiple("Which year?")],
        "art": [multiple("Who painted it?"), multiple("Shared question?")],
        "books": [multiple("Who wrote it?"), multiple("Shared question?")],
        "musicals-and-theatres": [multiple("Which show?"), multiple("Which theatre?")],
    }
    for name, questions in files.items():
        (tmp_path / f"{name}.json").write_text(
            json.dumps({"questions": questions}), encoding="utf-8"
        )
    return tmp_path


def seed(data_dir: Path) -> str:
    """Run the seed command and return what it printed.

    Args:
        data_dir (Path): The folder of snapshot files.

    Returns:
        str: The command's output.
    """
    out = io.StringIO()
    call_command("seed_curated_packs", data_dir=data_dir, stdout=out)
    return out.getvalue()


# The done-when: running it twice adds no duplicates.


def test_seeding_twice_adds_nothing_the_second_time(
    snapshot: Path, categories: dict[str, Category]
) -> None:
    """The second run finds every question already there.

    Args:
        snapshot (Path): The small snapshot.
        categories (dict[str, Category]): Our categories.
    """
    first = seed(snapshot)
    second = seed(snapshot)

    assert Pack.objects.count() == 4
    assert Question.objects.count() == 11
    assert "Open Trivia DB: Sports: 2 added, 0 already there, 0 skipped" in first
    assert "Open Trivia DB: Arts, books and stage: 5 added, 1 already there" in first
    assert "Open Trivia DB: Sports: 0 added, 2 already there, 0 skipped" in second


def test_an_edited_question_is_not_imported_again(
    snapshot: Path, categories: dict[str, Category]
) -> None:
    """The external ID comes from OpenTDB's text, not ours.

    Args:
        snapshot (Path): The small snapshot.
        categories (dict[str, Category]): Our categories.
    """
    seed(snapshot)
    Question.objects.filter(prompt="Who won?").update(prompt="Who won the cup?")

    seed(snapshot)

    assert Question.objects.filter(prompt__startswith="Who won").count() == 1


def test_the_real_snapshot_imports_cleanly(categories: dict[str, Category]) -> None:
    """Every question in the repo's snapshot is fit to publish.

    Args:
        categories (dict[str, Category]): Our categories.
    """
    output = seed(opentdb.DATA_DIR)

    assert " 0 skipped" in output
    assert "skipped 1" not in output
    questions = Question.objects.prefetch_related("options")
    assert questions.count() > 1000
    assert not [question for question in questions if question.problems()]


# What the import creates.


def test_packs_are_curated_and_credit_their_source(
    snapshot: Path, categories: dict[str, Category]
) -> None:
    """Each pack has no owner, and its source and licence.

    Args:
        snapshot (Path): The small snapshot.
        categories (dict[str, Category]): Our categories.
    """
    seed(snapshot)

    pack = Pack.objects.get(title="Open Trivia DB: Music")
    assert pack.is_curated
    assert (pack.source_name, pack.source_url, pack.licence_name, pack.licence_url) == (
        "Open Trivia Database",
        "https://opentdb.com/",
        "CC BY-SA 4.0",
        "https://creativecommons.org/licenses/by-sa/4.0/",
    )


def test_questions_go_in_the_mapped_category_and_can_be_used(
    snapshot: Path, categories: dict[str, Category], organisation: Organisation
) -> None:
    """Art, books and theatre fill Culture; all are usable at once.

    Args:
        snapshot (Path): The small snapshot.
        categories (dict[str, Category]): Our categories.
        organisation (Organisation): Any host's organisation.
    """
    seed(snapshot)

    culture = Question.objects.filter(category=categories["culture"])
    assert culture.count() == 5
    assert Question.objects.usable_by(organisation).count() == 11
    assert set(Question.objects.values_list("source", flat=True)) == {"curated"}


def test_true_or_false_shows_true_first(snapshot: Path, categories: dict[str, Category]) -> None:
    """True is option 1 and False option 2, as in the admin.

    Args:
        snapshot (Path): The small snapshot.
        categories (dict[str, Category]): Our categories.
    """
    seed(snapshot)

    question = Question.objects.get(prompt="Rugby has 11 players.")
    assert question.kind == Question.Kind.TRUE_FALSE
    assert list(question.options.values_list("text", "is_correct")) == [
        ("True", False),
        ("False", True),
    ]


def test_answer_order_is_the_same_on_every_run() -> None:
    """The order comes from the question's ID, not chance."""
    raw = multiple("Who won?")
    external_id = curated.fingerprint(raw["question"])

    orders = {tuple(curated.answers_in_order(raw, external_id)) for _ in range(5)}

    assert len(orders) == 1
    assert sorted(text for text, _ in orders.pop()) == ["Right", "Wrong 1", "Wrong 2", "Wrong 3"]


def test_spaces_are_tidied_but_the_fingerprint_ignores_them() -> None:
    """Stray spaces don't change a question's identity."""
    assert curated.tidy("  Who   won? ") == "Who won?"
    assert curated.fingerprint("Who  won? ") == curated.fingerprint("Who won?")
    assert curated.fingerprint("Who won?").startswith("opentdb:")
    assert len(curated.fingerprint("Who won?")) == len("opentdb:") + 64


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ({**multiple("Q"), "type": "picture"}, "unknown question type"),
        (multiple("Q" * 301), "question too long"),
        ({**true_false("Q"), "incorrect_answers": ["Maybe"]}, "true or false answers"),
        (multiple("Q", "Right", "A", "B", "C", "D"), "not 2 to 4 answers"),
        (multiple("Q", "Right", " "), "an empty answer"),
        (multiple("Q", "Right", "x" * 201), "answer too long"),
        (multiple("Q", "Right", "right"), "two answers the same"),
    ],
)
def test_questions_that_cannot_be_published_are_skipped(
    tmp_path: Path, categories: dict[str, Category], raw: dict[str, Any], reason: str
) -> None:
    """Each problem is counted with its reason, and nothing is added.

    Args:
        tmp_path (Path): A temporary folder for the snapshot.
        categories (dict[str, Category]): Our categories.
        raw (dict[str, Any]): A question with one problem.
        reason (str): The start of the reason expected.
    """
    assert (curated.problem(raw) or "").startswith(reason)
    for plan in curated.PACKS:
        for name in plan.files:
            questions = [raw] if name == "sports" else []
            (tmp_path / f"{name}.json").write_text(
                json.dumps({"questions": questions}), encoding="utf-8"
            )

    output = seed(tmp_path)

    assert "Sports: 0 added, 0 already there, 1 skipped" in output
    assert f"  skipped 1: {reason}" in output
    assert not Question.objects.exists()


def test_a_missing_file_imports_nothing(snapshot: Path, categories: dict[str, Category]) -> None:
    """The import is all or nothing.

    Args:
        snapshot (Path): The small snapshot.
        categories (dict[str, Category]): Our categories.
    """
    (snapshot / "books.json").unlink()

    with pytest.raises(CommandError, match=r"Snapshot file missing: .*books\.json"):
        seed(snapshot)

    assert not Pack.objects.exists()


def test_a_missing_category_is_explained(snapshot: Path, db: None) -> None:
    """Without the seeded categories, the command says to migrate.

    Args:
        snapshot (Path): The small snapshot.
        db (None): Database access.
    """
    Category.objects.filter(slug="sports").delete()

    with pytest.raises(CommandError, match=r"run `manage\.py migrate` first"):
        seed(snapshot)


# The new database rules.


def test_a_pack_with_a_source_must_name_its_licence(db: None) -> None:
    """The credit can't be left half filled in.

    Args:
        db (None): Database access.
    """
    with pytest.raises(IntegrityError, match="questions_pack_source_has_licence"):
        Pack.objects.create(title="Copied", source_name="Somewhere")


def test_an_external_id_belongs_to_one_question(question: Question) -> None:
    """Two questions can't share an ID, but many can have none.

    Args:
        question (Question): A question with no external ID.
    """
    other = Question.objects.get(pk=question.pk)
    other.pk = None
    other.save()
    Question.objects.update(external_id="")
    question.external_id = "opentdb:abc"
    question.save()

    other.external_id = "opentdb:abc"
    with transaction.atomic(), pytest.raises(IntegrityError, match="external_id_unique"):
        other.save()


# The credits page.


def test_the_credits_page_is_public_and_credits_each_source(
    client: Client, snapshot: Path, categories: dict[str, Category]
) -> None:
    """Signed-out visitors see the source, licence and packs.

    Args:
        client (Client): A signed-out client.
        snapshot (Path): The small snapshot.
        categories (dict[str, Category]): Our categories.
    """
    seed(snapshot)
    Pack.objects.create(title="Our own pack")

    response = client.get("/credits/")

    assertContains(response, '<a href="https://opentdb.com/">Open Trivia Database</a>', count=2)
    assertContains(
        response,
        '<a href="https://creativecommons.org/licenses/by-sa/4.0/" rel="license">CC BY-SA 4.0</a>',
    )
    assertContains(response, "<li>Open Trivia DB: Arts, books and stage</li>")
    assert "Our own pack" not in response.content.decode()


def test_the_credits_page_says_when_there_is_nothing_to_credit(client: Client, db: None) -> None:
    """With no imported packs, the page says so.

    Args:
        client (Client): A signed-out client.
        db (None): Database access.
    """
    assertContains(client.get("/credits/"), "No questions from outside sources yet.")


def test_every_page_links_to_the_credits(client: Client, db: None) -> None:
    """The footer link is on the sign-in page too.

    Args:
        client (Client): A signed-out client.
        db (None): Database access.
    """
    assertContains(client.get("/accounts/sign-in/"), '<a href="/credits/">Credits</a>')
