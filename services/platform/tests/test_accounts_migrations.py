"""Tests for data migration 0002: organisation to membership.

The test winds the test database back to migration 0001, saves a host
the old way, then runs 0002 and checks nothing was lost. It also runs
the migration backwards, which is what `migrate accounts 0001` does.
"""

from collections.abc import Callable
from typing import Any

# The type of the `migrate_to` fixture in conftest.py, which test
# modules can't import.
type MigrateTo = Callable[[list[tuple[str, str]]], Any]

BEFORE = [("accounts", "0001_initial")]
AFTER = [("accounts", "0002_membership")]


def test_0002_turns_each_hosts_organisation_into_an_owner_membership(
    migrate_to: MigrateTo,
) -> None:
    """Hosts keep their organisation, as its owner; staff stay without.

    Args:
        migrate_to (MigrateTo): Moves the database between
            migrations, and back to the newest afterwards.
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
    migrate_to: MigrateTo,
) -> None:
    """Going back to 0001 puts each organisation back on its host.

    Args:
        migrate_to (MigrateTo): Moves the database between
            migrations, and back to the newest afterwards.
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
