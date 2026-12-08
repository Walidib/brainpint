"""Tests for the Django admin pages for organisations, venues and users.

Django's own `UserAdmin` assumes a username field, so these tests load
every page and use the add form, to catch any field list that still
names one.
"""

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects

from brainpint_platform.accounts.models import Membership, Organisation, User, Venue

pytestmark = pytest.mark.django_db

PASSWORD = "correct-horse-battery-9"


@pytest.fixture
def staff_client(client: Client) -> Client:
    """Sign a superuser in to the test client.

    Args:
        client (Client): Django's test client.

    Returns:
        Client: The same client, signed in as a superuser.
    """
    client.force_login(User.objects.create_superuser("admin@brainpint.test", PASSWORD))
    return client


@pytest.mark.parametrize(
    "url",
    [
        "/admin/",
        "/admin/accounts/user/",
        "/admin/accounts/user/?q=redlion",
        "/admin/accounts/user/add/",
        "/admin/accounts/organisation/",
        "/admin/accounts/organisation/?q=red",
        "/admin/accounts/organisation/add/",
        "/admin/accounts/venue/",
        "/admin/accounts/venue/?q=bar",
        "/admin/accounts/venue/add/",
    ],
)
def test_admin_pages_load(staff_client: Client, host: User, url: str) -> None:
    """Every list, search and add page opens without an error.

    Args:
        staff_client (Client): A client signed in as a superuser.
        host (User): A host, so the lists are not empty.
        url (str): The admin page to open.
    """
    response = staff_client.get(url)

    assert response.status_code == 200


def test_user_page_shows_the_password_hash_not_the_password(
    staff_client: Client, host: User
) -> None:
    """Staff see the hashing algorithm, never a usable password.

    Args:
        staff_client (Client): A client signed in as a superuser.
        host (User): The host whose page is opened.
    """
    response = staff_client.get(f"/admin/accounts/user/{host.pk}/change/")

    assertContains(response, "sam@redlion.test")
    assertContains(response, "pbkdf2_sha256")
    assertNotContains(response, PASSWORD)


def test_organisation_page_lists_its_hosts_and_venues(
    staff_client: Client, organisation: Organisation, host: User
) -> None:
    """An organisation's members and venues are shown on its page.

    Args:
        staff_client (Client): A client signed in as a superuser.
        organisation (Organisation): An organisation with one venue.
        host (User): Its owner.
    """
    Venue.objects.create(organisation=organisation, name="Main Bar")

    response = staff_client.get(f"/admin/accounts/organisation/{organisation.pk}/change/")

    assertContains(response, "Main Bar")
    assertContains(response, "sam@redlion.test")


def test_staff_can_add_a_user(staff_client: Client) -> None:
    """The add-user form creates a user with a hashed password.

    The organisation is added afterwards, on the user's own page.

    Args:
        staff_client (Client): A client signed in as a superuser.
    """
    response = staff_client.post(
        "/admin/accounts/user/add/",
        {
            "email": "alex@redlion.test",
            "usable_password": "true",
            "password1": PASSWORD,
            "password2": PASSWORD,
        },
    )

    user = User.objects.get(email="alex@redlion.test")
    assertRedirects(response, f"/admin/accounts/user/{user.pk}/change/")
    assert user.check_password(PASSWORD)
    assert user.organisation is None
    assert not user.is_staff


def test_user_page_shows_the_organisation_and_role(staff_client: Client, host: User) -> None:
    """A user's page has the membership table, with one row at most.

    Args:
        staff_client (Client): A client signed in as a superuser.
        host (User): A host who owns The Red Lion.
    """
    response = staff_client.get(f"/admin/accounts/user/{host.pk}/change/")

    assertContains(response, "The Red Lion")
    assertContains(response, 'name="memberships-MAX_NUM_FORMS" value="1"')


def test_user_list_runs_the_same_queries_however_many_users(
    staff_client: Client, organisation: Organisation, host: User
) -> None:
    """The organisation column does not cost one query per row.

    The list is loaded with one host, then with four; the number of
    queries must not grow. This is how an N+1 problem is caught.

    Args:
        staff_client (Client): A client signed in as a superuser.
        organisation (Organisation): The Red Lion.
        host (User): Its owner.
    """
    with CaptureQueriesContext(connection) as one_host:
        response = staff_client.get("/admin/accounts/user/")
    assertContains(response, "The Red Lion")

    for name in ("alex", "jo", "kim"):
        user = User.objects.create_user(f"{name}@redlion.test", PASSWORD)
        Membership.objects.create(user=user, organisation=organisation)
    with CaptureQueriesContext(connection) as four_hosts:
        staff_client.get("/admin/accounts/user/")

    assert len(four_hosts) == len(one_host)


def test_hosts_cannot_open_the_admin(client: Client, host: User) -> None:
    """A signed-in host who is not staff is sent to the admin sign-in.

    Args:
        client (Client): Django's test client.
        host (User): A host without staff rights.
    """
    client.force_login(host)

    response = client.get("/admin/")

    assertRedirects(response, "/admin/login/?next=/admin/")
