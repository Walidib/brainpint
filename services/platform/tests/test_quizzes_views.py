"""Tests for the quiz builder's pages.

Each change is tried the two ways the page sends it: as an HTMX
request, which gets back just the changed part of the page, and as a
plain form post (JavaScript off), which is redirected to the builder.
"""

from collections.abc import Callable
from typing import Any

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects

from brainpint_platform.accounts.models import Membership, Organisation, User
from brainpint_platform.questions.models import Category, Pack, Question
from brainpint_platform.quizzes.models import (
    MAX_QUESTIONS_PER_ROUND,
    MAX_ROUNDS,
    Quiz,
    Round,
    RoundQuestion,
)
from brainpint_platform.quizzes.picking import add_question

pytestmark = pytest.mark.django_db

# The type of the `make_question` fixture in conftest.py.
type MakeQuestion = Callable[..., Question]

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
def rival_client(db: None) -> Client:
    """Sign in a host from another organisation.

    Args:
        db (None): Database access.

    Returns:
        Client: A new client, signed in as The Crown's owner.
    """
    rival = User.objects.create_user("kim@crown.test")
    Membership.objects.create(
        user=rival, organisation=Organisation.objects.create(name="The Crown")
    )
    client = Client()
    client.force_login(rival)
    return client


def url(quiz: Quiz, path: str = "") -> str:
    """Build a URL under a quiz's builder.

    Args:
        quiz (Quiz): The quiz.
        path (str): The rest of the path, for example "rounds/".

    Returns:
        str: For example "/quizzes/3/rounds/".
    """
    return f"/quizzes/{quiz.pk}/{path}"


def round_url(round_: Round, path: str = "") -> str:
    """Build a URL under one round.

    Args:
        round_ (Round): The round.
        path (str): The rest of the path, for example "up/".

    Returns:
        str: For example "/quizzes/3/rounds/7/up/".
    """
    return f"/quizzes/{round_.quiz_id}/rounds/{round_.pk}/{path}"


def round_fields(round_: Round, **values: Any) -> dict[str, Any]:
    """Build the POST data of a round's form, with its prefix.

    Args:
        round_ (Round): The round.
        **values (Any): Field values, for example category=3.

    Returns:
        dict[str, Any]: For example {"round-7-category": 3}.
    """
    data = {"title": round_.title, "category": round_.category_id or "", **values}
    return {f"round-{round_.pk}-{name}": value for name, value in data.items()}


def titles(quiz: Quiz) -> list[str]:
    """List a quiz's rounds as players will see them, in order.

    Args:
        quiz (Quiz): The quiz.

    Returns:
        list[str]: Each round's display title.
    """
    return [str(round_) for round_ in quiz.rounds.all()]


# Signing in and ownership.


def test_signed_out_visitors_are_sent_to_sign_in(client: Client) -> None:
    """The quiz pages need a signed-in host.

    Args:
        client (Client): A signed-out client.
    """
    assertRedirects(
        client.get("/quizzes/"), "/accounts/sign-in/?next=/quizzes/", fetch_redirect_response=False
    )


def test_staff_without_an_organisation_are_told_why_they_cant_build(client: Client) -> None:
    """A 403 page explains that quizzes belong to an organisation.

    Args:
        client (Client): Django's test client.
    """
    client.force_login(User.objects.create_superuser("admin@brainpint.test", "x-pass-1234"))

    response = client.get("/quizzes/")

    assert response.status_code == 403
    assertContains(response, "you aren&#x27;t in one", status_code=403)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", ""),
        ("post", "settings/"),
        ("post", "rounds/"),
        ("post", "rounds/{round}/"),
        ("post", "rounds/{round}/up/"),
        ("post", "rounds/{round}/down/"),
        ("post", "rounds/{round}/delete/"),
        ("get", "rounds/{round}/picker/"),
        ("post", "rounds/{round}/questions/"),
        ("post", "rounds/{round}/questions/{entry}/delete/"),
        ("post", "rounds/{round}/fill/"),
    ],
)
def test_another_organisations_quiz_is_not_found(
    rival_client: Client, quiz: Quiz, make_question: MakeQuestion, method: str, path: str
) -> None:
    """Every builder URL answers 404 to other organisations' hosts.

    Args:
        rival_client (Client): A host from The Crown.
        quiz (Quiz): The Red Lion's quiz.
        make_question (MakeQuestion): Makes published questions.
        method (str): "get" or "post".
        path (str): The URL under the quiz, with placeholders.
    """
    round_ = quiz.rounds.get()
    entry = RoundQuestion.objects.create(round=round_, question=make_question("Q"), position=1)

    response = getattr(rival_client, method)(
        url(quiz, path.format(round=round_.pk, entry=entry.pk)), headers=HTMX
    )

    assert response.status_code == 404
    assert RoundQuestion.objects.count() == 1


def test_changes_must_be_posted(host_client: Client, quiz: Quiz) -> None:
    """A GET to a view that changes things is refused (405).

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
    """
    assert host_client.get(url(quiz, "rounds/")).status_code == 405
    assert quiz.rounds.count() == 1


# The list and the new-quiz form.


def test_the_list_shows_the_organisations_quizzes_with_counts(
    host_client: Client, quiz: Quiz, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """Counts are right even with several rounds and questions.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, with one round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    second = Round.objects.create(quiz=quiz, position=2)
    for number in range(3):
        add_question(second, organisation, make_question(f"Q{number}").pk)
    Quiz.objects.create(
        organisation=Organisation.objects.create(name="The Crown"), title="Not ours"
    )

    response = host_client.get("/quizzes/")

    assertContains(response, "Friday quiz")
    assertContains(response, "2 rounds,")
    assertContains(response, "3 questions,")
    assertNotContains(response, "Not ours")


def test_the_list_says_when_there_are_no_quizzes(host_client: Client) -> None:
    """A host with no quizzes is told so.

    Args:
        host_client (Client): The Red Lion's host, with no quizzes.
    """
    assertContains(host_client.get("/quizzes/"), "You haven't made a quiz yet.")


def test_a_new_quiz_belongs_to_the_hosts_organisation_and_has_a_round(
    host_client: Client, host: User, organisation: Organisation
) -> None:
    """A new quiz gets its owner and author, then opens the builder.

    Args:
        host_client (Client): The Red Lion's host.
        host (User): The host.
        organisation (Organisation): The Red Lion.
    """
    response = host_client.post(
        "/quizzes/new/", {"title": "Christmas quiz", "seconds_per_question": "45"}
    )

    quiz = Quiz.objects.get()
    assertRedirects(response, url(quiz))
    assert (quiz.organisation, quiz.created_by, quiz.seconds_per_question) == (
        organisation,
        host,
        45,
    )
    assert titles(quiz) == ["Mixed bag"]


def test_an_invalid_new_quiz_shows_the_form_again(host_client: Client) -> None:
    """A missing title and too few seconds are explained.

    Args:
        host_client (Client): The Red Lion's host.
    """
    response = host_client.post("/quizzes/new/", {"title": "", "seconds_per_question": "5"})

    assertContains(response, "This field is required.")
    assertContains(response, "greater than or equal to 10")
    assert not Quiz.objects.exists()


def test_the_new_quiz_form_opens(host_client: Client) -> None:
    """The form page loads.

    Args:
        host_client (Client): The Red Lion's host.
    """
    assertContains(host_client.get("/quizzes/new/"), "Create quiz")


# The builder page.


def test_the_builder_shows_each_rounds_questions_and_picker(
    host_client: Client, quiz: Quiz, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """The full page passes every round detail to the round template.

    This failed once, when the page's include left out the newer
    details and each round rendered with no questions or picker.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    add_question(quiz.rounds.get(), organisation, make_question("Who sang Purple Rain?").pk)

    response = host_client.get(url(quiz))

    assertContains(response, "Who sang Purple Rain?")
    assertContains(response, f"1 of {MAX_QUESTIONS_PER_ROUND} questions")
    assertContains(response, "Choose questions")
    assertContains(response, "Fill at random")
    assertContains(response, "vendor/htmx-2.0.11.min.js")
    assertContains(response, "X-CSRFToken")


def test_a_lone_round_offers_no_move_or_remove(
    host_client: Client, quiz: Quiz, make_question: MakeQuestion
) -> None:
    """With one round, neither the page nor a redrawn round offers them.

    This failed once, when a round redrawn on its own didn't know it
    was the only one.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, with one round.
        make_question (MakeQuestion): Makes published questions.
    """
    round_ = quiz.rounds.get()
    redrawn = host_client.post(
        round_url(round_, "questions/"), {"question": make_question("Q").pk}, headers=HTMX
    )

    for response in (host_client.get(url(quiz)), redrawn):
        assertNotContains(response, "Move round 1")
        assertNotContains(response, "Remove round 1")


def test_the_builder_runs_the_same_number_of_queries_however_big(
    host_client: Client, quiz: Quiz, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """No query per round or per question (the N+1 problem).

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, with one round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    add_question(quiz.rounds.get(), organisation, make_question("First").pk)
    with CaptureQueriesContext(connection) as small:
        host_client.get(url(quiz))

    for position in range(2, 5):
        round_ = Round.objects.create(quiz=quiz, position=position)
        for number in range(3):
            add_question(round_, organisation, make_question(f"Q{position}-{number}").pk)
    with CaptureQueriesContext(connection) as big:
        host_client.get(url(quiz))

    assert len(big) == len(small)


# Quiz settings.


def test_saving_settings_with_htmx_returns_the_settings_section(
    host_client: Client, quiz: Quiz
) -> None:
    """The answer is the section alone, saying it was saved.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
    """
    response = host_client.post(
        url(quiz, "settings/"),
        {"title": "Friday night", "seconds_per_question": "60"},
        headers=HTMX,
    )

    assertContains(response, '<section id="settings"')
    assertContains(response, "Saved.")
    assertNotContains(response, "<html")
    quiz.refresh_from_db()
    assert (quiz.title, quiz.seconds_per_question) == ("Friday night", 60)


def test_invalid_settings_are_explained_and_not_saved(host_client: Client, quiz: Quiz) -> None:
    """200 seconds is refused with a reason.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
    """
    response = host_client.post(
        url(quiz, "settings/"), {"title": "X", "seconds_per_question": "200"}, headers=HTMX
    )

    assertContains(response, "less than or equal to 120")
    assertNotContains(response, "Saved.")
    quiz.refresh_from_db()
    assert quiz.seconds_per_question == 30


def test_refused_settings_keep_the_saved_title_in_the_heading(
    host_client: Client, quiz: Quiz
) -> None:
    """A valid new title is not shown when the save as a whole fails.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, "Friday quiz".
    """
    response = host_client.post(
        url(quiz, "settings/"), {"title": "Renamed", "seconds_per_question": "200"}, headers=HTMX
    )

    assertContains(response, '<h1 id="settings-heading">Friday quiz</h1>')
    assertContains(response, 'value="Renamed"')


@pytest.mark.parametrize(
    ("path", "data"),
    [
        ("settings/", {"title": "Plain", "seconds_per_question": "30"}),
        ("rounds/", {}),
        ("rounds/{round}/", {}),
        ("rounds/{round}/down/", {}),
        ("rounds/{round}/fill/", {"up_to": "5"}),
        ("rounds/{round}/questions/", {"question": "{question}"}),
    ],
)
def test_without_javascript_each_change_returns_to_the_builder(
    host_client: Client,
    quiz: Quiz,
    make_question: MakeQuestion,
    path: str,
    data: dict[str, str],
) -> None:
    """A plain form post is redirected back (Post/Redirect/Get).

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
        make_question (MakeQuestion): Makes published questions.
        path (str): The URL under the quiz, with placeholders.
        data (dict[str, str]): The form's fields, with placeholders.
    """
    round_ = quiz.rounds.get()
    Round.objects.create(quiz=quiz, position=2)
    question = make_question("Q")
    fields = {name: value.format(question=question.pk) for name, value in data.items()}
    if path == "rounds/{round}/":
        fields = round_fields(round_)

    response = host_client.post(url(quiz, path.format(round=round_.pk)), fields)

    assertRedirects(response, url(quiz))


# Rounds.


def test_adding_a_round_puts_it_last_and_announces_it(host_client: Client, quiz: Quiz) -> None:
    """The answer is the whole rounds section, with a note.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, with one round.
    """
    response = host_client.post(url(quiz, "rounds/"), headers=HTMX)

    assertContains(response, '<section id="rounds"')
    assertContains(response, "Round 2 added.")
    assert [round_.position for round_ in quiz.rounds.all()] == [1, 2]


def test_a_quiz_has_at_most_ten_rounds(host_client: Client, quiz: Quiz) -> None:
    """The eleventh round is refused and the button disappears.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, with one round.
    """
    for position in range(2, MAX_ROUNDS + 1):
        Round.objects.create(quiz=quiz, position=position)

    response = host_client.post(url(quiz, "rounds/"), headers=HTMX)

    assertContains(response, f"at most {MAX_ROUNDS} rounds")
    assertNotContains(response, "Add a round")
    assert quiz.rounds.count() == MAX_ROUNDS


def test_choosing_a_category_removes_questions_from_other_categories(
    host_client: Client,
    quiz: Quiz,
    organisation: Organisation,
    make_question: MakeQuestion,
    music: Category,
    film: Category,
) -> None:
    """A mixed round set to Music keeps its music questions only.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, with one mixed round.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
        music (Category): The new category.
        film (Category): Another category.
    """
    round_ = quiz.rounds.get()
    for prompt, category in (("Song", music), ("Movie", film), ("Album", music)):
        add_question(round_, organisation, make_question(prompt, category=category).pk)

    response = host_client.post(
        round_url(round_), round_fields(round_, category=music.pk), headers=HTMX
    )

    assertContains(response, "Round 1: Music")
    assertContains(response, "1 question from other categories removed.")
    assert [(e.position, e.question.prompt) for e in round_.round_questions.all()] == [
        (1, "Song"),
        (2, "Album"),
    ]


def test_a_round_title_can_be_changed(host_client: Client, quiz: Quiz) -> None:
    """A title replaces "Mixed bag" in the heading.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
    """
    round_ = quiz.rounds.get()

    response = host_client.post(
        round_url(round_), round_fields(round_, title="Picture round"), headers=HTMX
    )

    assertContains(response, "Round 1: Picture round")
    assertContains(response, "Saved.")


def test_an_invalid_round_is_explained_and_not_saved(host_client: Client, quiz: Quiz) -> None:
    """A title over 60 characters is refused.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
    """
    round_ = quiz.rounds.get()

    response = host_client.post(
        round_url(round_), round_fields(round_, title="x" * 61), headers=HTMX
    )

    assertContains(response, "at most 60 characters")
    round_.refresh_from_db()
    assert round_.title == ""


def test_rounds_move_up_and_down(host_client: Client, quiz: Quiz) -> None:
    """Moving swaps neighbours; moving past either end changes nothing.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
    """
    first = quiz.rounds.get()
    first.title = "A"
    first.save()
    second = Round.objects.create(quiz=quiz, position=2, title="B")

    response = host_client.post(round_url(second, "up/"), headers=HTMX)
    assertContains(response, "B is now round 1.")
    assert titles(quiz) == ["B", "A"]

    host_client.post(round_url(second, "up/"), headers=HTMX)
    host_client.post(round_url(first, "down/"), headers=HTMX)
    assert titles(quiz) == ["B", "A"]

    host_client.post(round_url(second, "down/"), headers=HTMX)
    assert titles(quiz) == ["A", "B"]


def test_removing_a_round_renumbers_the_rest(host_client: Client, quiz: Quiz) -> None:
    """Removing round 1 of 3 leaves rounds 1 and 2.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
    """
    first = quiz.rounds.get()
    Round.objects.create(quiz=quiz, position=2, title="B")
    Round.objects.create(quiz=quiz, position=3, title="C")

    response = host_client.post(round_url(first, "delete/"), headers=HTMX)

    assertContains(response, "Mixed bag removed.")
    assert [(r.position, str(r)) for r in quiz.rounds.all()] == [(1, "B"), (2, "C")]


def test_the_last_round_cannot_be_removed(host_client: Client, quiz: Quiz) -> None:
    """A quiz keeps at least one round.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, with one round.
    """
    response = host_client.post(round_url(quiz.rounds.get(), "delete/"), headers=HTMX)

    assertContains(response, "A quiz needs at least one round.")
    assert quiz.rounds.count() == 1


def test_changing_rounds_moves_the_quiz_to_the_top_of_the_list(
    host_client: Client, quiz: Quiz, organisation: Organisation
) -> None:
    """A change to a round counts as a change to the quiz.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, the older of two.
        organisation (Organisation): The Red Lion.
    """
    Quiz.objects.create(organisation=organisation, title="Newer quiz")

    host_client.post(url(quiz, "rounds/"), headers=HTMX)

    assert list(Quiz.objects.values_list("title", flat=True)) == ["Friday quiz", "Newer quiz"]


# Questions.


def test_the_picker_lists_candidates_for_htmx(
    host_client: Client, quiz: Quiz, make_question: MakeQuestion
) -> None:
    """The answer is the results alone, searched as asked.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
        make_question (MakeQuestion): Makes published questions.
    """
    make_question("Who wrote Wonderwall?", answer="Noel Gallagher")
    make_question("Who sang Purple Rain?")

    response = host_client.get(
        round_url(quiz.rounds.get(), "picker/"), {"search": "gallagher"}, headers=HTMX
    )

    assertContains(response, "Who wrote Wonderwall?")
    assertNotContains(response, "Purple Rain")
    assertNotContains(response, "<html")


def test_the_picker_without_javascript_opens_on_the_builder_page(
    host_client: Client, quiz: Quiz, make_question: MakeQuestion, curated_pack: Pack
) -> None:
    """A plain search reloads the builder with this round's results.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
        make_question (MakeQuestion): Makes published questions.
        curated_pack (Pack): The pack searched in.
    """
    make_question("Who sang Purple Rain?")

    response = host_client.get(
        round_url(quiz.rounds.get(), "picker/"), {"search": "", "pack": str(curated_pack.pk)}
    )

    assertContains(response, "<html")
    assertContains(response, '<details class="picker" open>')
    assertContains(response, "Who sang Purple Rain?")
    assertContains(response, f'<option value="{curated_pack.pk}" selected>')


def test_the_picker_says_when_nothing_matches(host_client: Client, quiz: Quiz) -> None:
    """An empty search result explains what is listed.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, with no questions in the bank.
    """
    response = host_client.get(
        round_url(quiz.rounds.get(), "picker/"), {"pack": "not-a-number"}, headers=HTMX
    )

    assertContains(response, "No questions match.")


def test_adding_a_question_keeps_the_picker_open_on_the_same_search(
    host_client: Client, quiz: Quiz, make_question: MakeQuestion
) -> None:
    """The redrawn round has the question and the same search.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
        make_question (MakeQuestion): Makes published questions.
    """
    question = make_question("Who sang Purple Rain?")
    make_question("Who sang Purple Haze?")
    round_ = quiz.rounds.get()

    response = host_client.post(
        round_url(round_, "questions/"),
        {"question": question.pk, "search": "purple", "pack": ""},
        headers=HTMX,
    )

    assertContains(response, "Added: Who sang Purple Rain?")
    assertContains(response, '<details class="picker" open>')
    assertContains(response, 'value="purple"')
    assertContains(response, "Add: Who sang Purple Haze?")
    assert [e.question for e in round_.round_questions.all()] == [question]


@pytest.mark.parametrize(
    ("value", "message"),
    [("", "Choose a question to add."), ("999999", "That question can&#x27;t be added")],
)
def test_a_bad_question_choice_is_explained(
    host_client: Client, quiz: Quiz, value: str, message: str
) -> None:
    """A missing or unknown question ID is refused with a reason.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
        value (str): The "question" field sent.
        message (str): The explanation expected.
    """
    response = host_client.post(
        round_url(quiz.rounds.get(), "questions/"), {"question": value}, headers=HTMX
    )

    assertContains(response, message)
    assert not RoundQuestion.objects.exists()


def test_removing_a_question_is_announced(
    host_client: Client, quiz: Quiz, organisation: Organisation, make_question: MakeQuestion
) -> None:
    """The redrawn round says the question was removed.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
        organisation (Organisation): The Red Lion.
        make_question (MakeQuestion): Makes published questions.
    """
    round_ = quiz.rounds.get()
    add_question(round_, organisation, make_question("Q").pk)
    entry = round_.round_questions.get()

    response = host_client.post(round_url(round_, f"questions/{entry.pk}/delete/"), headers=HTMX)

    assertContains(response, "Question removed.")
    assert not RoundQuestion.objects.exists()


@pytest.mark.parametrize(
    ("questions_in_bank", "up_to", "message"),
    [
        (5, "3", "3 questions added at random."),
        (1, "3", "1 question added at random."),
        (0, "3", "No more questions to add"),
        (5, "", "Say how many questions the round should have."),
    ],
)
def test_fill_at_random_says_what_it_did(
    host_client: Client,
    quiz: Quiz,
    make_question: MakeQuestion,
    questions_in_bank: int,
    up_to: str,
    message: str,
) -> None:
    """Each outcome of filling has its own message.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz, with one empty round.
        make_question (MakeQuestion): Makes published questions.
        questions_in_bank (int): How many questions could be added.
        up_to (str): The "up_to" field sent.
        message (str): The message expected.
    """
    for number in range(questions_in_bank):
        make_question(f"Q{number}")

    response = host_client.post(
        round_url(quiz.rounds.get(), "fill/"), {"up_to": up_to}, headers=HTMX
    )

    assertContains(response, message)


def test_a_full_round_offers_no_more_questions(
    host_client: Client, quiz: Quiz, make_question: MakeQuestion
) -> None:
    """At 20 questions the fill form and picker go, and fill refuses.

    Args:
        host_client (Client): The Red Lion's host.
        quiz (Quiz): Its quiz.
        make_question (MakeQuestion): Makes published questions.
    """
    for number in range(MAX_QUESTIONS_PER_ROUND):
        make_question(f"Q{number}")
    round_ = quiz.rounds.get()
    host_client.post(round_url(round_, "fill/"), {"up_to": "20"}, headers=HTMX)

    response = host_client.post(round_url(round_, "fill/"), {"up_to": "20"}, headers=HTMX)

    assertContains(response, "This round is already full.")
    assertNotContains(response, "Choose questions")
    assertNotContains(response, "Fill at random")
