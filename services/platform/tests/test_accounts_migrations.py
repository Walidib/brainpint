"""Tests for data migration 0002: organisation to membership.

The test winds the test database back to migration 0001, saves a host
the old way, then runs 0002 and checks nothing was lost. It also runs
the migration backwards, which is what `migrate accounts 0001` does.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

BEFORE = [("accounts", "0001_initial")]
AFTER = [("accounts", "0002_membership")]


def migrate_to(targets: list[tuple[str, str]]) -> Any:
    """Move the test database to the given migrations.

    Args:
        targets (list[tuple[str, str]]): (app, migration) pairs to end
            at, for example [("accounts", "0001_initial")].

    Returns:
        Any: The app registry as of those migrations, whose models
            match the database at that point (not models.py).
    """
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


@pytest.fixture
def at_latest_migration(transactional_db: None) -> Iterator[None]:
    """Put the database back on the newest migrations after the test.

    Other tests expect the newest schema, so this runs even when the
    test fails.

    Args:
        transactional_db (None): pytest-django's database access with
            real commits, which schema changes need.

    Yields:
        None: Control to the test.
    """
    yield
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())


def test_0002_turns_each_hosts_organisation_into_an_owner_membership(
    at_latest_migration: None,
) -> None:
    """Hosts keep their organisation, as its owner; staff stay without.

    Args:
        at_latest_migration (None): Restores the schema afterwards.
    """
    old_apps = migrate_to(BEFORE)
    organisation = old_apps.get_model("accounts", "Organisation").objects.create(
        name="The Red Lion"
    )
    old_user = old_apps.get_model("accounts", "User")
    host = old_user.objects.create(email="sam@redlion.test", organisation=organisation)
    staff = old_user.objects.create(email="admin@brainpint.test", is_staff=True)

    new_apps = migrate_to(AFTER)
    membership_model = new_apps.get_model("accounts", "Membership")

    membership = membership_model.objects.get()
    assert membership.user_id == host.pk
    assert membership.organisation_id == organisation.pk
    assert membership.role == "owner"
    assert not membership_model.objects.filter(user_id=staff.pk).exists()


def test_0002_can_be_reversed_without_losing_the_organisation(
    at_latest_migration: None,
) -> None:
    """Going back to 0001 puts each organisation back on its host.

    Args:
        at_latest_migration (None): Restores the schema afterwards.
    """
    new_apps = migrate_to(AFTER)
    organisation = new_apps.get_model("accounts", "Organisation").objects.create(
        name="The Red Lion"
    )
    host = new_apps.get_model("accounts", "User").objects.create(email="sam@redlion.test")
    new_apps.get_model("accounts", "Membership").objects.create(
        user_id=host.pk, organisation_id=organisation.pk, role="owner"
    )

    old_apps = migrate_to(BEFORE)

    assert old_apps.get_model("accounts", "User").objects.get().organisation_id == organisation.pk
