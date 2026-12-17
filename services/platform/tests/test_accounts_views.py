"""Tests for signing up, signing in, signing out and private pages."""

from collections.abc import Iterator

import pytest
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver
from pytest_django.asserts import assertContains, assertNotContains, assertRedirects

from brainpint_platform.accounts.forms import SignUpForm
from brainpint_platform.accounts.models import Membership, Organisation, User

pytestmark = pytest.mark.django_db

PASSWORD = "correct-horse-battery-9"

# The only views a signed-out visitor may reach. Adding a public page
# means adding it here too, on purpose.
PUBLIC_VIEWS = {
    "healthz",
    "accounts:sign_up",
    "accounts:sign_in",
    "credits",
    # Tells a signed-out big screen to load again, and nothing else.
    "games:screen_now",
}


def sign_up_data(**overrides: str) -> dict[str, str]:
    """Build a valid sign-up form submission.

    Args:
        **overrides (str): Fields to change, by name, for example
            `password2="different"`.

    Returns:
        dict[str, str]: The POST data, by field name.
    """
    data = {
        "email": "jo@crown.test",
        "password1": PASSWORD,
        "password2": PASSWORD,
        "organisation_name": "The Crown",
    }
    data.update(overrides)
    return data


def _named_patterns(
    patterns: list[URLPattern | URLResolver], namespace: str = ""
) -> Iterator[tuple[str, URLPattern]]:
    """Walk the URL configuration and yield every named route.

    The Django admin is skipped: it has its own sign-in and staff
    checks.

    Args:
        patterns (list[URLPattern | URLResolver]): The routes at one
            level of the URL configuration.
        namespace (str): The namespace prefix so far, such as
            "accounts:".

    Yields:
        tuple[str, URLPattern]: Each route's full name, such as
            "accounts:home", and the route itself.
    """
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            if pattern.app_name == "admin":
                continue
            prefix = f"{namespace}{pattern.namespace}:" if pattern.namespace else namespace
            yield from _named_patterns(pattern.url_patterns, prefix)
        elif pattern.name:
            yield f"{namespace}{pattern.name}", pattern


def test_only_the_intended_views_are_public() -> None:
    """Every view is private unless it is listed in `PUBLIC_VIEWS`.

    `LoginRequiredMiddleware` keeps a view private unless it is marked
    `@login_not_required`. This test fails if a view is made public
    by mistake, or if a public one is made private by mistake.
    """
    public = {
        name
        for name, pattern in _named_patterns(get_resolver().url_patterns)
        if getattr(pattern.callback, "login_required", True) is False
    }

    assert public == PUBLIC_VIEWS


def test_private_pages_send_visitors_to_sign_in(client: Client) -> None:
    """A signed-out visitor is redirected to sign in, then sent back.

    Args:
        client (Client): Django's test client, signed out.
    """
    response = client.get("/")

    assertRedirects(response, "/accounts/sign-in/?next=/")


def test_home_shows_the_signed_in_hosts_organisation(client: Client, host: User) -> None:
    """A signed-in host sees their own organisation's name.

    Args:
        client (Client): Django's test client.
        host (User): A host at The Red Lion.
    """
    client.force_login(host)

    response = client.get("/")

    assertContains(response, "The Red Lion")
    assertContains(response, "sam@redlion.test")


def test_sign_up_creates_the_organisation_and_host_and_signs_in(client: Client) -> None:
    """A valid sign-up makes both records and lands on the home page.

    Args:
        client (Client): Django's test client, signed out.
    """
    response = client.post("/accounts/sign-up/", sign_up_data())

    assertRedirects(response, "/")
    user = User.objects.get(email="jo@crown.test")
    assert user.organisation is not None
    assert user.organisation.name == "The Crown"
    assert user.memberships.get().role == Membership.Role.OWNER
    assert user.check_password(PASSWORD)
    assert client.session["_auth_user_id"] == str(user.pk)


def test_sign_up_refuses_an_email_already_used_in_another_case(client: Client, host: User) -> None:
    """The form explains the problem and creates nothing.

    Args:
        client (Client): Django's test client, signed out.
        host (User): An existing host, sam@redlion.test.
    """
    response = client.post("/accounts/sign-up/", sign_up_data(email="SAM@redlion.test"))

    assertContains(response, "An account with this email address already exists.")
    assert User.objects.count() == 1
    assert Organisation.objects.count() == 1


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"password2": "something-else-entirely-1"}, "match"),
        ({"password1": "short", "password2": "short"}, "too short"),
        ({"password1": "password", "password2": "password"}, "too common"),
        ({"organisation_name": ""}, "This field is required"),
    ],
)
def test_sign_up_with_bad_details_creates_nothing(
    client: Client, overrides: dict[str, str], message: str
) -> None:
    """Invalid details show an error and leave the database untouched.

    Args:
        client (Client): Django's test client, signed out.
        overrides (dict[str, str]): The fields that make the form
            invalid.
        message (str): Part of the error the visitor should see.
    """
    response = client.post("/accounts/sign-up/", sign_up_data(**overrides))

    assertContains(response, message)
    assert not User.objects.exists()
    assert not Organisation.objects.exists()


def test_sign_up_rolls_back_the_organisation_if_saving_the_host_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The organisation and host are saved together or not at all.

    Saving the host is made to fail after the organisation has been
    inserted; `transaction.atomic` must undo that insert.

    Args:
        monkeypatch (pytest.MonkeyPatch): Makes `User.save` fail for
            this test only.
    """
    form = SignUpForm(data=sign_up_data())
    assert form.is_valid()

    def broken_save(self: User, *args: object, **kwargs: object) -> None:
        """Fail the way a lost database connection would.

        Args:
            self (User): The user being saved.
            *args (object): Ignored.
            **kwargs (object): Ignored.

        Raises:
            RuntimeError: Always.
        """
        raise RuntimeError("database went away")

    monkeypatch.setattr(User, "save", broken_save)

    with pytest.raises(RuntimeError):
        form.save()

    assert not Organisation.objects.exists()


def test_sign_up_form_refuses_commit_false() -> None:
    """The form saves both records, so it refuses commit=False."""
    form = SignUpForm(data=sign_up_data())
    assert form.is_valid()

    with pytest.raises(ValueError, match="commit=False"):
        form.save(commit=False)


@pytest.mark.parametrize("url", ["/accounts/sign-up/", "/accounts/sign-in/"])
def test_signed_in_hosts_skip_sign_up_and_sign_in(client: Client, host: User, url: str) -> None:
    """Someone already signed in goes straight to their home page.

    Args:
        client (Client): Django's test client.
        host (User): The signed-in host.
        url (str): The page they try to open.
    """
    client.force_login(host)

    response = client.get(url)

    assertRedirects(response, "/")


def test_sign_in_ignores_the_case_of_the_email(client: Client, host: User) -> None:
    """Hosts can type their email in any case.

    Args:
        client (Client): Django's test client, signed out.
        host (User): A host whose email is sam@redlion.test.
    """
    response = client.post(
        "/accounts/sign-in/", {"username": "SAM@RedLion.test", "password": PASSWORD}
    )

    assertRedirects(response, "/")
    assert client.session["_auth_user_id"] == str(host.pk)


def test_sign_in_with_the_wrong_password_fails(client: Client, host: User) -> None:
    """A wrong password shows an error and signs no one in.

    Args:
        client (Client): Django's test client, signed out.
        host (User): The host whose account is tried.
    """
    response = client.post(
        "/accounts/sign-in/", {"username": "sam@redlion.test", "password": "wrong-password-1"}
    )

    assertContains(response, "Please enter a correct email address and password")
    assert "_auth_user_id" not in client.session


def test_sign_in_returns_to_the_page_asked_for(client: Client, host: User) -> None:
    """After signing in, the host goes to the page in `next`.

    Args:
        client (Client): Django's test client, signed out.
        host (User): The host signing in.
    """
    response = client.post(
        "/accounts/sign-in/?next=/healthz",
        {"username": "sam@redlion.test", "password": PASSWORD, "next": "/healthz"},
    )

    assertRedirects(response, "/healthz")


def test_sign_in_ignores_a_next_page_on_another_site(client: Client, host: User) -> None:
    """`next` cannot send a host off to another website.

    Args:
        client (Client): Django's test client, signed out.
        host (User): The host signing in.
    """
    response = client.post(
        "/accounts/sign-in/",
        {"username": "sam@redlion.test", "password": PASSWORD, "next": "https://evil.test/"},
    )

    assertRedirects(response, "/")


def test_sign_out_needs_a_post(client: Client, host: User) -> None:
    """A GET cannot sign anyone out, so a link or image cannot either.

    Args:
        client (Client): Django's test client.
        host (User): The signed-in host.
    """
    client.force_login(host)

    response = client.get("/accounts/sign-out/")

    assert response.status_code == 405
    assert "_auth_user_id" in client.session


def test_sign_out_ends_the_session(client: Client, host: User) -> None:
    """Signing out returns to the sign-in page with no one signed in.

    Args:
        client (Client): Django's test client.
        host (User): The signed-in host.
    """
    client.force_login(host)

    response = client.post("/accounts/sign-out/")

    assertRedirects(response, "/accounts/sign-in/")
    assert "_auth_user_id" not in client.session


def test_staff_see_an_admin_link_and_hosts_do_not(client: Client, host: User) -> None:
    """Only staff get a link to the Django admin in the header.

    Args:
        client (Client): Django's test client.
        host (User): A host without staff rights.
    """
    client.force_login(host)
    assertNotContains(client.get("/"), 'href="/admin/"')

    staff = User.objects.create_superuser("admin@brainpint.test", PASSWORD)
    client.force_login(staff)
    assertContains(client.get("/"), 'href="/admin/"')
