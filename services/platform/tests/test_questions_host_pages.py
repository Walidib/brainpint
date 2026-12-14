"""Tests for the pages where hosts write their own questions.

Hosts make packs, write questions as drafts, publish them when they
are complete, edit them (a published one only while it stays
complete), and delete them. Everything is limited to the host's own
organisation.
"""

from typing import Any

import pytest
from django.core.exceptions import ValidationError
from django.test import Client
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects

from brainpint_platform.accounts.models import Organisation, User
from brainpint_platform.questions.forms import QuestionForm
from brainpint_platform.questions.models import Category, Option, Pack, Question
from brainpint_platform.quizzes.models import Quiz, Round, RoundQuestion

pytestmark = pytest.mark.django_db

# The header HTMX adds to every request it makes.
HTMX = {"HX-Request": "true"}


@pytest.fixture
def host_client(client: Client, host: User) -> Client:
    """Sign the host in to the test client.

    Args:
        client (Client): Django's test client.
        host (User): The Red Lion's owner.

    Returns:
        Client: The same client, signed in.
    """
    client.force_login(host)
    return client


@pytest.fixture
def own_pack(organisation: Organisation, host: User) -> Pack:
    """Create a pack belonging to the host's organisation.

    Args:
        organisation (Organisation): The Red Lion.
        host (User): Its owner, who made the pack.

    Returns:
        Pack: A pack called "Christmas".
    """
    return Pack.objects.create(title="Christmas", organisation=organisation, created_by=host)


@pytest.fixture
def rival_pack(db: None) -> Pack:
    """Create a pack belonging to another organisation.

    Args:
        db (None): Database access.

    Returns:
        Pack: The Crown's pack, with one draft question.
    """
    pack = Pack.objects.create(
        title="Theirs", organisation=Organisation.objects.create(name="The Crown")
    )
    category, _ = Category.objects.get_or_create(slug="film", defaults={"name": "Film"})
    Question.objects.create(
        pack=pack, category=category, source=Question.Source.HOST, prompt="Their question"
    )
    return pack


def fields(category: Category, **overrides: Any) -> dict[str, Any]:
    """Build the question form's POST data for a complete question.

    Args:
        category (Category): The question's category.
        **overrides (Any): Fields to change or add.

    Returns:
        dict[str, Any]: A multiple choice question with two answers,
            the second one right, saved as a draft.
    """
    return {
        "prompt": "Who sang Fairytale of New York?",
        "kind": "multiple_choice",
        "category": category.pk,
        "answer_1": "Wham!",
        "answer_2": "The Pogues",
        "correct": "2",
        "seconds": "",
        "action": "save",
        **overrides,
    }


def options(question: Question) -> list[tuple[int, str, bool]]:
    """List a question's options as they are saved.

    Args:
        question (Question): The question.

    Returns:
        list[tuple[int, str, bool]]: Each option's position, text and
            whether it is right.
    """
    return list(question.options.values_list("position", "text", "is_correct"))


def new_url(pack: Pack) -> str:
    """Give the URL for writing a question in a pack.

    Args:
        pack (Pack): The pack.

    Returns:
        str: For example "/questions/packs/3/questions/new/".
    """
    return f"/questions/packs/{pack.pk}/questions/new/"


# Who can see what.


def test_staff_without_an_organisation_are_told_why(client: Client) -> None:
    """The 403 page says questions belong to an organisation.

    Args:
        client (Client): Django's test client.
    """
    client.force_login(User.objects.create_superuser("admin@brainpint.test", "x-pass-1234"))

    response = client.get("/questions/")

    assertContains(response, "Quizzes and questions belong to an organisation", status_code=403)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "packs/{pack}/"),
        ("post", "packs/{pack}/settings/"),
        ("get", "packs/{pack}/questions/new/"),
        ("post", "packs/{pack}/questions/new/"),
        ("get", "{question}/"),
        ("post", "{question}/"),
        ("get", "{question}/delete/"),
        ("post", "{question}/delete/"),
    ],
)
def test_other_organisations_packs_and_questions_are_not_found(
    host_client: Client, rival_pack: Pack, music: Category, method: str, path: str
) -> None:
    """Every pack and question page answers 404 for someone else's.

    Args:
        host_client (Client): The Red Lion's host.
        rival_pack (Pack): The Crown's pack.
        music (Category): A category for the form.
        method (str): "get" or "post".
        path (str): The URL under /questions/, with placeholders.
    """
    question = rival_pack.questions.get()
    url = "/questions/" + path.format(pack=rival_pack.pk, question=question.pk)

    response = getattr(host_client, method)(url, fields(music))

    assert response.status_code == 404
    question.refresh_from_db()
    assert question.prompt == "Their question"


def test_curated_packs_and_questions_cannot_be_edited(
    host_client: Client, question: Question, curated_pack: Pack
) -> None:
    """Hosts use curated questions in quizzes, but can't change them.

    Args:
        host_client (Client): The Red Lion's host.
        question (Question): A question in a curated pack.
        curated_pack (Pack): That pack.
    """
    assert host_client.get(f"/questions/packs/{curated_pack.pk}/").status_code == 404
    assert host_client.get(f"/questions/{question.pk}/").status_code == 404


# Packs.


def test_the_pack_list_counts_published_and_unpublished_questions(
    host_client: Client, own_pack: Pack, rival_pack: Pack, make_question: Any
) -> None:
    """Each pack shows its counts; other organisations' packs don't.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        rival_pack (Pack): The Crown's pack.
        make_question (Any): Makes published questions.
    """
    make_question("One", pack=own_pack)
    make_question("Two", pack=own_pack)
    make_question("Draft", pack=own_pack, status=Question.Status.DRAFT)

    response = host_client.get("/questions/")

    assertContains(response, "Christmas")
    assertContains(response, "2 published,")
    assertContains(response, "1 not published yet")
    assertNotContains(response, "Theirs")


def test_the_pack_list_says_when_there_are_none(host_client: Client) -> None:
    """A host with no packs is told so.

    Args:
        host_client (Client): The Red Lion's host.
    """
    assertContains(host_client.get("/questions/"), "You haven't made a pack yet.")


def test_a_new_pack_belongs_to_the_hosts_organisation(
    host_client: Client, host: User, organisation: Organisation
) -> None:
    """The organisation and author come from the signed-in host.

    Args:
        host_client (Client): The Red Lion's host.
        host (User): The host.
        organisation (Organisation): The Red Lion.
    """
    response = host_client.post(
        "/questions/packs/new/", {"title": "Christmas", "description": "Festive"}
    )

    pack = Pack.objects.get()
    assertRedirects(response, f"/questions/packs/{pack.pk}/")
    assert (pack.organisation, pack.created_by, pack.source_name) == (organisation, host, "")


def test_a_pack_needs_a_title(host_client: Client) -> None:
    """The list is shown again with the error.

    Args:
        host_client (Client): The Red Lion's host.
    """
    response = host_client.post("/questions/packs/new/", {"title": ""})

    assertContains(response, "This field is required.")
    assert not Pack.objects.exists()


def test_the_pack_page_lists_its_questions(
    host_client: Client, own_pack: Pack, make_question: Any
) -> None:
    """Questions link to their edit pages, with their status.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        make_question (Any): Makes published questions.
    """
    question = make_question("Who sang it?", pack=own_pack)

    response = host_client.get(f"/questions/packs/{own_pack.pk}/")

    assertContains(response, f'<a href="/questions/{question.pk}/">Who sang it?</a>')
    assertContains(response, "Published · Multiple choice · Music")
    assertContains(response, "Write a question")


def test_an_empty_pack_says_so(host_client: Client, own_pack: Pack) -> None:
    """A pack with no questions says so.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its empty pack.
    """
    assertContains(
        host_client.get(f"/questions/packs/{own_pack.pk}/"), "This pack has no questions yet."
    )


def test_renaming_a_pack_with_htmx_returns_its_details(
    host_client: Client, own_pack: Pack
) -> None:
    """The answer is the details section, saying it was saved.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
    """
    response = host_client.post(
        f"/questions/packs/{own_pack.pk}/settings/", {"title": "Xmas"}, headers=HTMX
    )

    assertContains(response, '<h1 id="pack-heading">Xmas</h1>')
    assertContains(response, "Saved.")
    assertNotContains(response, "<html")


def test_a_refused_rename_keeps_the_saved_title_in_the_heading(
    host_client: Client, own_pack: Pack
) -> None:
    """The heading never shows a title that wasn't saved.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack, "Christmas".
    """
    response = host_client.post(
        f"/questions/packs/{own_pack.pk}/settings/",
        {"title": "Xmas", "description": "x" * 5},
        headers=HTMX,
    )
    assertContains(response, "Saved.")

    response = host_client.post(
        f"/questions/packs/{own_pack.pk}/settings/", {"title": ""}, headers=HTMX
    )

    assertContains(response, '<h1 id="pack-heading">Xmas</h1>')
    assertNotContains(response, "Saved.")


def test_renaming_a_pack_without_javascript_returns_to_it(
    host_client: Client, own_pack: Pack
) -> None:
    """A plain form post is redirected back to the pack.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
    """
    response = host_client.post(f"/questions/packs/{own_pack.pk}/settings/", {"title": "Xmas"})

    assertRedirects(response, f"/questions/packs/{own_pack.pk}/")


# Writing and editing.


def test_a_new_question_is_a_draft_written_by_the_host(
    host_client: Client, host: User, own_pack: Pack, music: Category
) -> None:
    """Saving a draft records the host, the source and the answers.

    Args:
        host_client (Client): The Red Lion's host.
        host (User): The host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    response = host_client.post(new_url(own_pack), fields(music))

    assertRedirects(response, f"/questions/packs/{own_pack.pk}/")
    question = Question.objects.get(pack=own_pack)
    assert (question.status, question.source, question.created_by) == ("draft", "host", host)
    assert options(question) == [(1, "Wham!", False), (2, "The Pogues", True)]


def test_the_form_offers_both_kinds_of_answer(host_client: Client, own_pack: Pack) -> None:
    """Both answer sections are on the page; CSS shows one.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
    """
    response = host_client.get(new_url(own_pack))

    assertContains(response, 'class="answers-mc"')
    assertContains(response, 'class="answers-tf"')
    assertContains(response, "Answer 4 is right")
    assertContains(response, "Save and publish")


def test_empty_answer_boxes_are_closed_up(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """Answers in boxes 1, 3 and 4 become options 1, 2 and 3.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    host_client.post(
        new_url(own_pack),
        fields(music, answer_2="", answer_3="The Pogues", answer_4="Slade", correct="3"),
    )

    question = Question.objects.get(pack=own_pack)
    assert options(question) == [(1, "Wham!", False), (2, "The Pogues", True), (3, "Slade", False)]


def test_the_right_answer_cannot_be_an_empty_box(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """Marking an empty box as right is refused, even for a draft.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    response = host_client.post(new_url(own_pack), fields(music, correct="3"))

    assertContains(response, "The answer marked as right is empty.")
    assert not Question.objects.filter(pack=own_pack).exists()


def test_a_true_or_false_question_saves_true_then_false(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """The multiple choice boxes are ignored for true or false.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    host_client.post(
        new_url(own_pack),
        fields(music, kind="true_false", true_false_answer="False", correct="1"),
    )

    question = Question.objects.get(pack=own_pack)
    assert question.kind == "true_false"
    assert options(question) == [(1, "True", False), (2, "False", True)]


def test_seconds_out_of_range_are_explained_on_the_field(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """5 seconds gets the field's message, not the database's.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    response = host_client.post(new_url(own_pack), fields(music, seconds="5"))

    assertContains(response, "Ensure this value is greater than or equal to 10.")
    assertNotContains(response, "Constraint")


@pytest.mark.parametrize(
    ("overrides", "shown"),
    [
        ({}, ['value="The Pogues"', 'value="2" id="id_correct_1" checked']),
        (
            {"kind": "true_false", "true_false_answer": "True"},
            ['value="True" id="id_true_false_answer_0" checked'],
        ),
    ],
)
def test_editing_shows_the_saved_answers(
    host_client: Client,
    own_pack: Pack,
    music: Category,
    overrides: dict[str, str],
    shown: list[str],
) -> None:
    """The edit page fills the answer boxes and choices back in.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
        overrides (dict[str, str]): Changes to the question saved.
        shown (list[str]): HTML expected on the edit page.
    """
    host_client.post(new_url(own_pack), fields(music, **overrides))
    question = Question.objects.get(pack=own_pack)

    response = host_client.get(f"/questions/{question.pk}/")

    for html in shown:
        assertContains(response, html)


def test_editing_a_draft_with_no_right_answer_marks_none(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """An unfinished draft shows its answers with none chosen.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    host_client.post(new_url(own_pack), fields(music, correct=""))
    question = Question.objects.get(pack=own_pack)

    response = host_client.get(f"/questions/{question.pk}/")

    assertContains(response, 'value="Wham!"')
    assertNotContains(response, 'name="correct" value="1" id="id_correct_0" checked')
    assertNotContains(response, 'name="correct" value="2" id="id_correct_1" checked')


def test_editing_a_draft_replaces_its_answers(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """Moving the right answer and dropping one works in one save.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    host_client.post(new_url(own_pack), fields(music, answer_3="Slade"))
    question = Question.objects.get(pack=own_pack)

    host_client.post(
        f"/questions/{question.pk}/", fields(music, answer_1="Slade", answer_3="", correct="1")
    )

    assert Question.objects.filter(pack=own_pack).count() == 1
    assert options(question) == [(1, "Slade", True), (2, "The Pogues", False)]


def test_the_form_always_saves_its_options() -> None:
    """Saving without committing is refused; options need the row."""
    with pytest.raises(ValueError, match="always saves"):
        QuestionForm().save(commit=False)


# Publishing.


def test_a_complete_question_is_published_and_can_go_in_a_quiz(
    host_client: Client, own_pack: Pack, music: Category, quiz: Quiz
) -> None:
    """The done-when: write it, publish it, add it to a quiz.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
        quiz (Quiz): The Red Lion's quiz, with one round.
    """
    response = host_client.post(new_url(own_pack), fields(music, action="publish"))

    assertRedirects(response, f"/questions/packs/{own_pack.pk}/")
    question = Question.objects.get(pack=own_pack)
    assert question.status == Question.Status.PUBLISHED
    assert question.published_at is not None

    round_ = quiz.rounds.get()
    picker = host_client.get(
        f"/quizzes/{quiz.pk}/rounds/{round_.pk}/picker/", {"search": "fairytale"}, headers=HTMX
    )
    assertContains(picker, "Who sang Fairytale of New York?")
    host_client.post(
        f"/quizzes/{quiz.pk}/rounds/{round_.pk}/questions/",
        {"question": question.pk},
        headers=HTMX,
    )
    assert list(round_.round_questions.values_list("question", flat=True)) == [question.pk]


def test_an_incomplete_question_is_kept_as_a_draft_with_reasons(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """Nothing typed is lost; its page says what is missing.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    response = host_client.post(
        new_url(own_pack), fields(music, answer_2="", correct="1", action="publish")
    )

    question = Question.objects.get(pack=own_pack)
    assertRedirects(response, f"/questions/{question.pk}/")
    assert question.status == Question.Status.DRAFT
    page = host_client.get(f"/questions/{question.pk}/")
    assertContains(page, "Saved as a draft. Before you can publish it:")
    assertContains(page, "A multiple choice question needs 2 to 4 options.")


def test_a_question_in_review_can_be_published_by_the_host(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """A question staff put in review goes straight to published.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    host_client.post(new_url(own_pack), fields(music))
    question = Question.objects.get(pack=own_pack)
    question.submit_for_review()

    host_client.post(f"/questions/{question.pk}/", fields(music, action="publish"))

    question.refresh_from_db()
    assert question.status == Question.Status.PUBLISHED


def test_publishing_is_refused_if_the_status_changed_meanwhile(
    host_client: Client,
    own_pack: Pack,
    music: Category,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If another change wins the race, the draft stays a draft.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
        monkeypatch (pytest.MonkeyPatch): Makes the status move fail.
    """
    host_client.post(new_url(own_pack), fields(music))
    question = Question.objects.get(pack=own_pack)

    def changed_meanwhile(self: Question) -> None:
        """Act as if someone else moved the question first.

        Args:
            self (Question): The question being published.

        Raises:
            ValidationError: Always, as a guarded move that lost.
        """
        raise ValidationError("Status changed.", code="invalid_status_change")

    monkeypatch.setattr(Question, "publish", changed_meanwhile)

    response = host_client.post(f"/questions/{question.pk}/", fields(music, action="publish"))

    assertRedirects(response, f"/questions/{question.pk}/")
    question.refresh_from_db()
    assert question.status == Question.Status.DRAFT


def test_a_published_question_can_be_improved(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """A complete edit is saved and the question stays published.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    host_client.post(new_url(own_pack), fields(music, action="publish"))
    question = Question.objects.get(pack=own_pack)
    page = host_client.get(f"/questions/{question.pk}/")
    assertContains(page, "Save changes")
    assertNotContains(page, "Save and publish")

    host_client.post(f"/questions/{question.pk}/", fields(music, answer_3="Slade"))

    question.refresh_from_db()
    assert question.status == Question.Status.PUBLISHED
    assert len(options(question)) == 3


def test_an_edit_that_breaks_a_published_question_saves_nothing(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """The whole save is rolled back, options included.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    host_client.post(new_url(own_pack), fields(music, action="publish"))
    question = Question.objects.get(pack=own_pack)

    response = host_client.post(
        f"/questions/{question.pk}/",
        fields(music, prompt="Changed", answer_2="", correct="1"),
    )

    assertContains(response, "Not saved. A published question has to stay complete:")
    assertContains(response, "A multiple choice question needs 2 to 4 options.")
    question.refresh_from_db()
    assert question.prompt == "Who sang Fairytale of New York?"
    assert question.status == Question.Status.PUBLISHED
    assert options(question) == [(1, "Wham!", False), (2, "The Pogues", True)]


def test_a_forged_publish_on_a_published_question_just_saves(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """Asking to publish again changes nothing about its status.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    host_client.post(new_url(own_pack), fields(music, action="publish"))
    question = Question.objects.get(pack=own_pack)
    published_at = question.published_at

    response = host_client.post(f"/questions/{question.pk}/", fields(music, action="publish"))

    assertRedirects(response, f"/questions/packs/{own_pack.pk}/")
    question.refresh_from_db()
    assert (question.status, question.published_at) == ("published", published_at)


# Deleting.


def test_deleting_asks_first_and_counts_the_quizzes(
    host_client: Client, own_pack: Pack, music: Category, quiz: Quiz
) -> None:
    """The confirmation page says how many quizzes use the question.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
        quiz (Quiz): A quiz with one round.
    """
    host_client.post(new_url(own_pack), fields(music, action="publish"))
    question = Question.objects.get(pack=own_pack)
    second_round = Round.objects.create(quiz=quiz, position=2)
    for round_ in (quiz.rounds.get(position=1), second_round):
        RoundQuestion.objects.create(round=round_, question=question, position=1)

    response = host_client.get(f"/questions/{question.pk}/delete/")

    assertContains(response, "It is used in 1 quiz, and will be")
    assertContains(response, "taken out of it.")
    assert Question.objects.filter(pk=question.pk).exists()


def test_deleting_takes_it_out_of_quizzes_without_gaps(
    host_client: Client, own_pack: Pack, music: Category, quiz: Quiz, make_question: Any
) -> None:
    """The round's later questions move up a place.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
        quiz (Quiz): A quiz with one round.
        make_question (Any): Makes published questions.
    """
    host_client.post(new_url(own_pack), fields(music, action="publish"))
    question = Question.objects.get(pack=own_pack)
    round_ = quiz.rounds.get()
    RoundQuestion.objects.create(round=round_, question=question, position=1)
    RoundQuestion.objects.create(round=round_, question=make_question("Next"), position=2)

    response = host_client.post(f"/questions/{question.pk}/delete/")

    assertRedirects(response, f"/questions/packs/{own_pack.pk}/")
    assert not Question.objects.filter(pk=question.pk).exists()
    assert not Option.objects.filter(question_id=question.pk).exists()
    assert list(round_.round_questions.values_list("position", "question__prompt")) == [
        (1, "Next")
    ]


def test_an_unused_question_is_deleted_without_mentioning_quizzes(
    host_client: Client, own_pack: Pack, music: Category
) -> None:
    """The quiz warning only appears when a quiz uses the question.

    Args:
        host_client (Client): The Red Lion's host.
        own_pack (Pack): Its pack.
        music (Category): The question's category.
    """
    host_client.post(new_url(own_pack), fields(music))
    question = Question.objects.get(pack=own_pack)

    response = host_client.get(f"/questions/{question.pk}/delete/")

    assertContains(response, "This can't be undone.")
    assertNotContains(response, "It is used in")


def test_home_links_to_your_questions(host_client: Client) -> None:
    """A host's home page links to their packs.

    Args:
        host_client (Client): The Red Lion's host.
    """
    assertContains(host_client.get("/"), '<a href="/questions/">Your questions</a>')
