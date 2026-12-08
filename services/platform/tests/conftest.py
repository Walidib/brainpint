"""Shared pytest fixtures for the platform tests.

pytest finds this file by its name and makes every fixture in it
available to the tests in this folder, with no import needed.
"""

import pytest

from brainpint_platform.accounts.models import Membership, Organisation, User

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
