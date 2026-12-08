"""Shared pytest fixtures for the platform tests.

pytest finds this file by its name and makes every fixture in it
available to the tests in this folder, with no import needed.
"""

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from brainpint_platform.accounts.models import Membership, Organisation, User
from brainpint_platform.questions.models import Category, Option, Pack, Question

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
