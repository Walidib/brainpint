"""Shared pytest fixtures for the platform tests.

pytest finds this file by its name and makes every fixture in it
available to the tests in this folder, with no import needed.
"""

from collections.abc import Callable, Iterator
from typing import Any
from uuid import uuid4

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import Client
from django.utils import timezone
from pytest_django import Settings
from redis import Redis

from brainpint_platform.accounts.models import Membership, Organisation, User
from brainpint_platform.questions.models import Category, Option, Pack, Question
from brainpint_platform.quizzes.models import Quiz, Round, RoundQuestion

# Moves the test database to some migrations and returns the models as
# they were there; see the `migrate_to` fixture.
type MigrateTo = Callable[[list[tuple[str, str]]], Any]

# A password that passes every AUTH_PASSWORD_VALIDATORS rule. It is a
# test value only and never used outside the test database.
HOST_PASSWORD = "correct-horse-battery-9"


@pytest.fixture
def organisation(db: None) -> Organisation:
    """Create an organisation with no hosts.

    Args:
        db (None): pytest-django's fixture that allows database access
            and rolls everything back after the test.

    Returns:
        Organisation: A saved organisation called "The Red Lion".
    """
    return Organisation.objects.create(name="The Red Lion")


@pytest.fixture
def host(organisation: Organisation) -> User:
    """Create a host who owns `organisation`.

    Args:
        organisation (Organisation): The host's organisation, from the
            fixture above.

    Returns:
        User: A saved host, sam@redlion.test, whose password is
            `HOST_PASSWORD`, with an owner membership of
            `organisation`.
    """
    user = User.objects.create_user("sam@redlion.test", HOST_PASSWORD)
    Membership.objects.create(user=user, organisation=organisation, role=Membership.Role.OWNER)
    return user


@pytest.fixture
def music(db: None) -> Category:
    """Return the Music category.

    Migration 0002 adds it, but tests that use `transactional_db` empty
    every table when they finish, so it is created again if missing.

    Args:
        db (None): pytest-django's database access.

    Returns:
        Category: The category with the slug "music".
    """
    category, _ = Category.objects.get_or_create(slug="music", defaults={"name": "Music"})
    return category


@pytest.fixture
def curated_pack(db: None) -> Pack:
    """Create a curated pack, which belongs to no organisation.

    Args:
        db (None): pytest-django's database access.

    Returns:
        Pack: A saved pack called "Nineties Pop".
    """
    return Pack.objects.create(title="Nineties Pop")


@pytest.fixture
def question(curated_pack: Pack, music: Category) -> Question:
    """Create a complete draft question, ready to go for review.

    Args:
        curated_pack (Pack): The pack it goes in.
        music (Category): Its category.

    Returns:
        Question: A saved multiple choice draft with three options,
            the first of them correct.
    """
    question = Question.objects.create(
        pack=curated_pack,
        category=music,
        source=Question.Source.CURATED,
        prompt="Which band released Wonderwall in 1995?",
    )
    for position, text in enumerate(("Oasis", "Blur", "Pulp"), start=1):
        Option.objects.create(
            question=question, position=position, text=text, is_correct=position == 1
        )
    return question


# Makes a published question; see the `make_question` fixture.
type MakeQuestion = Callable[..., Question]


@pytest.fixture
def make_question(music: Category, curated_pack: Pack) -> MakeQuestion:
    """Give the test a way to make complete, published questions.

    Args:
        music (Category): The default category.
        curated_pack (Pack): The default pack.

    Returns:
        MakeQuestion: A function taking a prompt and, optionally,
            `pack`, `category`, `status` and `answer`, that saves a
            question with two options (the answer correct) and returns
            it. It is published unless another status is given.
    """

    def make(
        prompt: str,
        *,
        pack: Pack | None = None,
        category: Category | None = None,
        status: str = Question.Status.PUBLISHED,
        answer: str = "Yes",
    ) -> Question:
        """Save one question; see the fixture's docstring.

        Args:
            prompt (str): The question text.
            pack (Pack | None): Its pack; the curated pack if None.
            category (Category | None): Its category; Music if None.
            status (str): Its status; published by default.
            answer (str): The correct option's text.

        Returns:
            Question: The saved question.
        """
        published = status == Question.Status.PUBLISHED
        question = Question.objects.create(
            pack=pack or curated_pack,
            category=category or music,
            source=Question.Source.CURATED,
            prompt=prompt,
            status=status,
            published_at=timezone.now() if published else None,
        )
        Option.objects.create(question=question, position=1, text=answer, is_correct=True)
        Option.objects.create(question=question, position=2, text="Something else")
        return question

    return make


@pytest.fixture
def migrate_to(transactional_db: None) -> Iterator[MigrateTo]:
    """Give the test a way to move the database between migrations.

    Afterwards the database goes back to the newest migrations, even
    if the test fails, because other tests expect the newest schema.

    Args:
        transactional_db (None): pytest-django's database access with
            real commits, which schema changes need.

    Yields:
        MigrateTo: A function that takes (app, migration) pairs to end
            at, for example [("accounts", "0001_initial")], moves the
            database there and returns the app registry as of those
            migrations, whose models match the database at that point
            (not models.py).
    """

    def migrate(targets: list[tuple[str, str]]) -> Any:
        """Move the database to `targets`; see the fixture's docstring.

        Args:
            targets (list[tuple[str, str]]): (app, migration) pairs.

        Returns:
            Any: The app registry as of those migrations.
        """
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    yield migrate
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())


@pytest.fixture
def film(db: None) -> Category:
    """Return the Film category, made again if a test emptied it.

    Args:
        db (None): pytest-django's database access.

    Returns:
        Category: The category with the slug "film".
    """
    category, _ = Category.objects.get_or_create(slug="film", defaults={"name": "Film"})
    return category


@pytest.fixture
def quiz(host: User) -> Quiz:
    """Create a quiz for the host's organisation with one mixed round.

    Args:
        host (User): The host, owner of The Red Lion.

    Returns:
        Quiz: "Friday quiz", 30 seconds per question, with one empty
            mixed-bag round at position 1.
    """
    organisation = host.organisation
    assert organisation is not None
    quiz = Quiz.objects.create(organisation=organisation, title="Friday quiz", created_by=host)
    Round.objects.create(quiz=quiz, position=1)
    return quiz


@pytest.fixture
def redis(settings: Settings) -> Iterator[Redis]:
    """Point the site at a corner of Redis that nothing else uses.

    Any test that opens a game needs this.

    Args:
        settings (Settings): pytest-django's settings, which go
            back to normal after the test.

    Yields:
        Redis: An open client. The test's keys all start with
            `settings.REDIS_PREFIX`, and are deleted afterwards.
    """
    settings.REDIS_PREFIX = f"test-{uuid4().hex}"
    with Redis.from_url(settings.REDIS_URL) as client:
        yield client
        for key in client.scan_iter(f"{settings.REDIS_PREFIX}:*"):
            client.delete(key)


@pytest.fixture
def ready_quiz(quiz: Quiz, music: Category, make_question: MakeQuestion) -> Quiz:
    """Make the host's quiz one that can be played.

    Args:
        quiz (Quiz): "Friday quiz", with one empty mixed round.
        music (Category): The second round's category.
        make_question (MakeQuestion): Makes published questions.

    Returns:
        Quiz: The quiz, with two questions in its mixed round, "Mixed
            one" and "Mixed two", then a Music round with one, "Music
            one".
    """
    mixed = quiz.rounds.get()
    second = Round.objects.create(quiz=quiz, position=2, category=music)
    for round_, position, prompt in [
        (mixed, 1, "Mixed one"),
        (mixed, 2, "Mixed two"),
        (second, 1, "Music one"),
    ]:
        RoundQuestion.objects.create(
            round=round_, question=make_question(prompt), position=position
        )
    return quiz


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
