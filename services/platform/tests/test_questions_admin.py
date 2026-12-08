"""Tests for the question bank's admin pages.

Besides loading every page, these post the question form as a browser
would, including the options table, because that is where the save
order matters: moving the correct answer from one row to another must
never leave two correct rows in the database, even for a moment.
"""

from typing import Any

import pytest
from django.contrib.auth.models import Permission
from django.contrib.messages import get_messages
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from pytest_django.asserts import assertContains, assertNotContains

from brainpint_platform.accounts.models import Organisation, User
from brainpint_platform.questions.models import Category, Option, Pack, Question

pytestmark = pytest.mark.django_db

PASSWORD = "correct-horse-battery-9"
QUESTIONS = "/admin/questions/question/"


@pytest.fixture
def staff(db: None) -> User:
    """Create a superuser.

    Args:
        db (None): Database access.

    Returns:
        User: A saved superuser.
    """
    return User.objects.create_superuser("admin@brainpint.test", PASSWORD)


@pytest.fixture
def staff_client(client: Client, staff: User) -> Client:
    """Sign the superuser in to the test client.

    Args:
        client (Client): Django's test client.
        staff (User): The superuser.

    Returns:
        Client: The same client, signed in.
    """
    client.force_login(staff)
    return client


def options_table(rows: list[dict[str, Any]], initial: int = 0) -> dict[str, Any]:
    """Build the POST data of the options table, as a browser would.

    Args:
        rows (list[dict[str, Any]]): One dict of fields per row, for
            example {"text": "Oasis", "is_correct": "on"}; existing
            rows also carry "id" and "question".
        initial (int): How many of the rows already exist.

    Returns:
        dict[str, Any]: The formset's fields, including its management
            form.
    """
    data: dict[str, Any] = {
        "options-TOTAL_FORMS": str(len(rows)),
        "options-INITIAL_FORMS": str(initial),
        "options-MIN_NUM_FORMS": "0",
        "options-MAX_NUM_FORMS": "4",
    }
    for index, row in enumerate(rows):
        for name, value in row.items():
            data[f"options-{index}-{name}"] = value
    return data


def question_form(pack: Pack, category: Category, **changes: Any) -> dict[str, Any]:
    """Build the POST data of the question's own fields.

    Args:
        pack (Pack): The pack to put it in.
        category (Category): Its category.
        **changes (Any): Fields to change from the defaults.

    Returns:
        dict[str, Any]: The fields, for a multiple choice question.
    """
    return {
        "pack": pack.pk,
        "kind": "multiple_choice",
        "prompt": "Which band released Wonderwall in 1995?",
        "category": category.pk,
        "source": "curated",
        "seconds": "",
        "true_false_answer": "",
        **changes,
    }


def existing_rows(question: Question) -> list[dict[str, Any]]:
    """Describe a question's saved options as rows of the table.

    Args:
        question (Question): The question.

    Returns:
        list[dict[str, Any]]: One row per option, as the page shows
            them.
    """
    return [
        {
            "id": option.pk,
            "question": question.pk,
            "text": option.text,
            **({"is_correct": "on"} if option.is_correct else {}),
        }
        for option in question.options.all()
    ]


def saved_options(question: Question) -> list[tuple[int, str, bool]]:
    """List a question's options as stored.

    Args:
        question (Question): The question.

    Returns:
        list[tuple[int, str, bool]]: Position, text and whether each
            option is correct.
    """
    return [(option.position, option.text, option.is_correct) for option in question.options.all()]


def run_action(client: Client, action: str, *questions: Question) -> list[str]:
    """Run a list action on some questions, as ticking them would.

    Args:
        client (Client): A signed-in client.
        action (str): The action's name.
        *questions (Question): The questions to tick.

    Returns:
        list[str]: The messages shown afterwards.
    """
    response = client.post(
        QUESTIONS,
        {"action": action, "_selected_action": [question.pk for question in questions]},
        follow=True,
    )
    return [message.message for message in get_messages(response.wsgi_request)]


@pytest.mark.parametrize(
    "url",
    [
        "/admin/questions/category/",
        "/admin/questions/category/add/",
        "/admin/questions/tag/",
        "/admin/questions/tag/add/",
        "/admin/questions/pack/",
        "/admin/questions/pack/?owner=curated",
        "/admin/questions/pack/?owner=organisation",
        "/admin/questions/pack/add/",
        QUESTIONS,
        QUESTIONS + "?q=wonderwall",
        QUESTIONS + "?q=oasis",
        QUESTIONS + "?owner=curated",
        QUESTIONS + "?owner=organisation",
        QUESTIONS + "?status__exact=draft",
        QUESTIONS + "add/",
    ],
)
def test_admin_pages_load(staff_client: Client, question: Question, url: str) -> None:
    """Every list, filter, search and add page opens without an error.

    Args:
        staff_client (Client): A client signed in as a superuser.
        question (Question): A question, so the lists aren't empty.
        url (str): The admin page to open.
    """
    assert staff_client.get(url).status_code == 200


def test_staff_can_add_a_question_with_its_options(
    staff_client: Client, staff: User, curated_pack: Pack, music: Category
) -> None:
    """Options are numbered in order and the author is recorded.

    Args:
        staff_client (Client): A signed-in client.
        staff (User): The superuser using it.
        curated_pack (Pack): The pack.
        music (Category): The category.
    """
    rows = [{"text": "Oasis", "is_correct": "on"}, {"text": "Blur"}, {"text": ""}, {"text": ""}]

    response = staff_client.post(
        QUESTIONS + "add/", {**question_form(curated_pack, music), **options_table(rows)}
    )

    assert response.status_code == 302
    question = Question.objects.get()
    assert question.created_by == staff
    assert question.status == Question.Status.DRAFT
    assert saved_options(question) == [(1, "Oasis", True), (2, "Blur", False)]


def test_two_correct_options_are_refused_with_a_message(
    staff_client: Client, curated_pack: Pack, music: Category
) -> None:
    """Ticking two options shows the form again, saving nothing.

    Args:
        staff_client (Client): A signed-in client.
        curated_pack (Pack): The pack.
        music (Category): The category.
    """
    rows = [{"text": "Oasis", "is_correct": "on"}, {"text": "Blur", "is_correct": "on"}]

    response = staff_client.post(
        QUESTIONS + "add/", {**question_form(curated_pack, music), **options_table(rows)}
    )

    assertContains(response, "Only one option can be correct.")
    assert not Question.objects.exists()


@pytest.mark.parametrize("new_correct", [1, 2], ids=["to-earlier-row", "to-later-row"])
def test_the_correct_answer_can_move_to_another_row(
    staff_client: Client, question: Question, new_correct: int
) -> None:
    """Moving the tick saves, in either direction.

    The fixture's first option is correct. Moving the tick to the
    second row, or setting up the third as correct and moving it back
    to the first, both need the old tick removed before the new one is
    saved.

    Args:
        staff_client (Client): A signed-in client.
        question (Question): A draft with Oasis (correct), Blur, Pulp.
        new_correct (int): The row index to tick instead.
    """
    if new_correct == 1:
        Option.objects.filter(question=question).update(is_correct=False)
        Option.objects.filter(question=question, position=3).update(is_correct=True)
    rows = existing_rows(question)
    for index, row in enumerate(rows):
        row.pop("is_correct", None)
        if index == new_correct - 1:
            row["is_correct"] = "on"

    response = staff_client.post(
        f"{QUESTIONS}{question.pk}/change/",
        {**question_form(question.pack, question.category), **options_table(rows, 3)},
    )

    assert response.status_code == 302
    correct = [text for _, text, is_correct in saved_options(question) if is_correct]
    assert correct == [rows[new_correct - 1]["text"]]


def test_deleting_an_option_renumbers_the_rest(staff_client: Client, question: Question) -> None:
    """Deleting the middle option leaves positions 1 and 2.

    Args:
        staff_client (Client): A signed-in client.
        question (Question): A draft with Oasis, Blur and Pulp.
    """
    rows = existing_rows(question)
    rows[1]["DELETE"] = "on"

    staff_client.post(
        f"{QUESTIONS}{question.pk}/change/",
        {**question_form(question.pack, question.category), **options_table(rows, 3)},
    )

    assert saved_options(question) == [(1, "Oasis", True), (2, "Pulp", False)]


def test_a_true_or_false_question_gets_its_two_options(
    staff_client: Client, curated_pack: Pack, music: Category
) -> None:
    """Choosing the answer writes True and False, ticking the answer.

    Args:
        staff_client (Client): A signed-in client.
        curated_pack (Pack): The pack.
        music (Category): The category.
    """
    form = question_form(
        curated_pack,
        music,
        kind="true_false",
        prompt="Oasis came from Manchester.",
        true_false_answer="True",
    )

    staff_client.post(QUESTIONS + "add/", {**form, **options_table([])})

    question = Question.objects.get()
    assert saved_options(question) == [(1, "True", True), (2, "False", False)]
    assert question.problems() == []
    page = staff_client.get(f"{QUESTIONS}{question.pk}/change/")
    assertContains(page, '<option value="True" selected>')


def test_actions_move_questions_through_the_workflow(
    staff_client: Client, question: Question
) -> None:
    """Submit, then publish, then return to draft, with messages.

    Args:
        staff_client (Client): A signed-in client.
        question (Question): A complete draft.
    """
    assert run_action(staff_client, "submit_for_review", question) == [
        "1 question sent for review."
    ]
    assert run_action(staff_client, "publish", question) == ["1 question published."]
    question.refresh_from_db()
    assert question.status == Question.Status.PUBLISHED

    assert run_action(staff_client, "return_to_draft", question) == [
        "1 question returned to draft."
    ]


def test_an_action_says_which_questions_it_could_not_move(
    staff_client: Client, question: Question
) -> None:
    """One question that can't move doesn't stop the others.

    Args:
        staff_client (Client): A signed-in client.
        question (Question): A complete draft.
    """
    incomplete = Question.objects.create(
        pack=question.pack, category=question.category, source="curated", prompt="Empty"
    )

    shown = run_action(staff_client, "submit_for_review", question, incomplete)

    assert shown[0] == "1 question sent for review."
    assert shown[1].startswith("\N{LEFT DOUBLE QUOTATION MARK}Empty")
    assert "Mark exactly one option as correct." in shown[1]
    incomplete.refresh_from_db()
    assert incomplete.status == Question.Status.DRAFT


def test_an_action_that_moves_nothing_only_explains_why(
    staff_client: Client, question: Question
) -> None:
    """Publishing a draft gives a warning and no success message.

    Args:
        staff_client (Client): A signed-in client.
        question (Question): A complete draft.
    """
    shown = run_action(staff_client, "publish", question)

    assert len(shown) == 1
    assert shown[0].endswith("wasn't published: A draft question can't be moved to published.")


def test_publish_is_only_offered_to_reviewers(client: Client, question: Question) -> None:
    """Staff without the publish permission neither see nor run it.

    Args:
        client (Client): Django's test client.
        question (Question): A complete draft, sent for review.
    """
    question.submit_for_review()
    writer = User.objects.create_user("writer@brainpint.test", PASSWORD, is_staff=True)
    writer.user_permissions.set(
        Permission.objects.filter(codename__in=["view_question", "change_question"])
    )
    client.force_login(writer)

    assertNotContains(client.get(QUESTIONS), 'value="publish"')
    run_action(client, "publish", question)
    question.refresh_from_db()
    assert question.status == Question.Status.REVIEW

    writer.user_permissions.add(Permission.objects.get(codename="publish_question"))
    writer = User.objects.get(pk=writer.pk)  # Permissions are cached on the user.
    client.force_login(writer)

    assertContains(client.get(QUESTIONS), 'value="publish"')


def test_a_question_in_review_cannot_be_edited(staff_client: Client, question: Question) -> None:
    """Its page has no inputs, and a posted change is ignored.

    Args:
        staff_client (Client): A signed-in client.
        question (Question): A complete draft, sent for review.
    """
    question.submit_for_review()
    url = f"{QUESTIONS}{question.pk}/change/"

    assertNotContains(staff_client.get(url), 'name="prompt"')
    staff_client.post(
        url,
        {
            **question_form(question.pack, question.category, prompt="Changed?"),
            **options_table([]),
        },
    )

    question.refresh_from_db()
    assert question.prompt == "Which band released Wonderwall in 1995?"
    assert len(saved_options(question)) == 3


def test_the_pack_list_shows_owners_and_counts(
    staff_client: Client, question: Question, organisation: Organisation
) -> None:
    """Curated packs say so; counts split published from the rest.

    Args:
        staff_client (Client): A signed-in client.
        question (Question): A draft in the curated pack.
        organisation (Organisation): The Red Lion.
    """
    Pack.objects.create(title="Pub favourites", organisation=organisation)
    question.submit_for_review()
    question.publish()

    response = staff_client.get("/admin/questions/pack/")

    assertContains(response, '<td class="field-owner">Curated</td>', html=True)
    assertContains(response, '<td class="field-owner">The Red Lion</td>', html=True)
    assertContains(response, '<td class="field-published_count">1</td>', html=True)
    assertContains(response, '<td class="field-question_count">1</td>', html=True)


def test_new_packs_record_who_made_them(
    staff_client: Client, staff: User, organisation: Organisation
) -> None:
    """The person who adds a pack is saved as its maker.

    Args:
        staff_client (Client): A signed-in client.
        staff (User): The superuser using it.
        organisation (Organisation): The pack's owner.
    """
    staff_client.post(
        "/admin/questions/pack/add/",
        {"title": "Pub favourites", "description": "", "organisation": organisation.pk},
    )

    assert Pack.objects.get().created_by == staff


def test_editing_a_pack_keeps_its_maker(client: Client, staff: User, curated_pack: Pack) -> None:
    """Someone else changing a pack doesn't become its maker.

    Args:
        client (Client): Django's test client.
        staff (User): The pack's maker.
        curated_pack (Pack): A curated pack.
    """
    curated_pack.created_by = staff
    curated_pack.save()
    client.force_login(User.objects.create_superuser("editor@brainpint.test", PASSWORD))

    client.post(
        f"/admin/questions/pack/{curated_pack.pk}/change/",
        {"title": "Nineties Pop Hits", "description": "", "organisation": ""},
    )

    curated_pack.refresh_from_db()
    assert curated_pack.title == "Nineties Pop Hits"
    assert curated_pack.created_by == staff


@pytest.mark.parametrize("url", [QUESTIONS, "/admin/questions/pack/"], ids=["questions", "packs"])
def test_lists_use_the_same_number_of_queries_however_long(
    staff_client: Client, question: Question, url: str
) -> None:
    """No list runs a query per row (the N+1 problem).

    Args:
        staff_client (Client): A signed-in client.
        question (Question): The first question, in its pack.
        url (str): The list to open.
    """
    with CaptureQueriesContext(connection) as short:
        staff_client.get(url)

    for number in range(3):
        pack = Pack.objects.create(title=f"Pack {number}")
        copy = Question.objects.create(
            pack=pack, category=question.category, source="curated", prompt=f"Q{number}"
        )
        Option.objects.create(question=copy, position=1, text="A", is_correct=True)
    with CaptureQueriesContext(connection) as long:
        staff_client.get(url)

    assert len(long) == len(short)
