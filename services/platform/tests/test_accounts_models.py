"""Tests for the accounts models: users, organisations, venues, members.

These run against real PostgreSQL, so the database's own constraints
are tested, not only the Python code.
"""

import pytest
from django.db import IntegrityError
from django.db.models import ProtectedError

from brainpint_platform.accounts.models import Membership, Organisation, User, Venue

pytestmark = pytest.mark.django_db


def test_create_user_hashes_the_password_and_gives_no_staff_rights() -> None:
    """A new host's password is hashed and they cannot use the admin."""
    user = User.objects.create_user("sam@redlion.test", "correct-horse-battery-9")

    assert user.password != "correct-horse-battery-9"
    assert user.check_password("correct-horse-battery-9")
    assert not user.is_staff
    assert not user.is_superuser
    assert user.is_active


def test_create_user_lowercases_the_email_domain() -> None:
    """The domain is lowercased; the part before the @ is kept as typed.

    Some mail servers treat the local part as case-sensitive, so
    Django leaves it alone; sign-in ignores case anyway.
    """
    user = User.objects.create_user("Sam@RedLion.TEST", "correct-horse-battery-9")

    assert user.email == "Sam@redlion.test"


def test_create_user_refuses_an_empty_email() -> None:
    """Every account must have an email address to sign in with."""
    with pytest.raises(ValueError, match="email address"):
        User.objects.create_user("", "correct-horse-battery-9")


def test_create_superuser_has_every_right() -> None:
    """`createsuperuser` makes staff superusers with no organisation."""
    user = User.objects.create_superuser("admin@brainpint.test", "correct-horse-battery-9")

    assert user.is_staff
    assert user.is_superuser
    assert user.organisation is None


@pytest.mark.parametrize("flag", ["is_staff", "is_superuser"])
def test_create_superuser_refuses_to_turn_off_its_rights(flag: str) -> None:
    """A superuser without staff or superuser rights is a mistake.

    Args:
        flag (str): The field the caller tries to set to False.
    """
    with pytest.raises(ValueError, match=flag):
        User.objects.create_superuser(
            "admin@brainpint.test", "correct-horse-battery-9", **{flag: False}
        )


def test_email_is_unique_without_regard_to_case_in_the_database() -> None:
    """PostgreSQL itself refuses the same email in another case.

    This is the case-insensitive unique index, tested directly, so it
    holds even if some future code skips the sign-up form's check.
    """
    User.objects.create_user("sam@redlion.test", "correct-horse-battery-9")

    with pytest.raises(IntegrityError):
        User.objects.create_user("SAM@redlion.test", "correct-horse-battery-9")


def test_get_by_natural_key_ignores_case(host: User) -> None:
    """Sign-in finds the account whatever case the email is typed in.

    Args:
        host (User): A host whose email is sam@redlion.test.
    """
    assert User.objects.get_by_natural_key("SAM@RedLion.Test") == host


def test_venue_names_are_unique_within_an_organisation_in_any_case(
    organisation: Organisation,
) -> None:
    """One organisation cannot have two venues with the same name.

    Args:
        organisation (Organisation): The organisation to add venues to.
    """
    Venue.objects.create(organisation=organisation, name="Main Bar")

    with pytest.raises(IntegrityError):
        Venue.objects.create(organisation=organisation, name="MAIN BAR")


def test_two_organisations_can_each_have_a_venue_with_the_same_name(
    organisation: Organisation,
) -> None:
    """Venue names only have to be unique inside one organisation.

    Args:
        organisation (Organisation): The first organisation.
    """
    other = Organisation.objects.create(name="The Crown")

    Venue.objects.create(organisation=organisation, name="Main Bar")
    Venue.objects.create(organisation=other, name="Main Bar")

    assert Venue.objects.filter(name="Main Bar").count() == 2


def test_a_host_can_run_several_venues_and_a_venue_can_have_several_hosts(
    organisation: Organisation, host: User
) -> None:
    """Hosts and venues are many-to-many.

    Args:
        organisation (Organisation): The organisation that owns the
            venues.
        host (User): The first host.
    """
    bar = Venue.objects.create(organisation=organisation, name="Main Bar")
    garden = Venue.objects.create(organisation=organisation, name="Beer Garden")
    relief = User.objects.create_user("alex@redlion.test", "correct-horse-battery-9")
    Membership.objects.create(user=relief, organisation=organisation)

    host.venues.add(bar, garden)
    relief.venues.add(bar)

    assert set(host.venues.all()) == {bar, garden}
    assert set(bar.hosts.all()) == {host, relief}
    assert set(organisation.hosts.all()) == {host, relief}


def test_an_organisation_with_hosts_cannot_be_deleted(
    organisation: Organisation, host: User
) -> None:
    """Deleting an organisation that still has hosts is refused.

    Args:
        organisation (Organisation): The organisation to try deleting.
        host (User): A host who still belongs to it.
    """
    with pytest.raises(ProtectedError):
        organisation.delete()


def test_deleting_an_organisation_deletes_its_venues(organisation: Organisation) -> None:
    """Venues go with their organisation.

    Args:
        organisation (Organisation): An organisation with no hosts.
    """
    Venue.objects.create(organisation=organisation, name="Main Bar")

    organisation.delete()

    assert not Venue.objects.exists()


def test_models_show_as_their_names(organisation: Organisation, host: User) -> None:
    """The admin and the shell show readable names, not "object (1)".

    Args:
        organisation (Organisation): An organisation named The Red Lion.
        host (User): A host whose email is sam@redlion.test.
    """
    venue = Venue.objects.create(organisation=organisation, name="Main Bar")

    assert str(organisation) == "The Red Lion"
    assert str(venue) == "Main Bar"
    assert str(host) == "sam@redlion.test"


def test_host_knows_their_organisation_through_their_membership(
    organisation: Organisation, host: User
) -> None:
    """`user.organisation` reads the host's one membership.

    Args:
        organisation (Organisation): The organisation the host owns.
        host (User): The host.
    """
    assert host.organisation == organisation
    assert list(host.organisations.all()) == [organisation]
    assert host.memberships.get().role == Membership.Role.OWNER


def test_a_new_member_is_a_host_unless_told_otherwise(organisation: Organisation) -> None:
    """Only sign-up makes owners; anyone else added starts as a host.

    Args:
        organisation (Organisation): The organisation joined.
    """
    user = User.objects.create_user("alex@redlion.test", "correct-horse-battery-9")

    membership = Membership.objects.create(user=user, organisation=organisation)

    assert membership.role == Membership.Role.HOST


def test_a_host_belongs_to_at_most_one_organisation_for_now(host: User) -> None:
    """The MVP rule, enforced by PostgreSQL: one organisation per host.

    Dropping the `accounts_membership_one_org_per_user` constraint is
    what will let freelance quizmasters join several.

    Args:
        host (User): A host who already owns The Red Lion.
    """
    other = Organisation.objects.create(name="The Crown")

    with pytest.raises(IntegrityError):
        Membership.objects.create(user=host, organisation=other)


def test_deleting_a_user_deletes_their_membership(organisation: Organisation, host: User) -> None:
    """Memberships go with the user; the organisation stays.

    Args:
        organisation (Organisation): The organisation the host owns.
        host (User): The host to delete.
    """
    host.delete()

    assert not Membership.objects.exists()
    assert Organisation.objects.filter(pk=organisation.pk).exists()


def test_membership_shows_who_where_and_role(host: User) -> None:
    """The admin shows memberships as readable text.

    Args:
        host (User): A host who owns The Red Lion.
    """
    assert str(host.memberships.get()) == "sam@redlion.test, owner at The Red Lion"
