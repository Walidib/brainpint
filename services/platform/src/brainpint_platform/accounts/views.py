"""Views for signing up, signing in and the host's home page."""

from django.contrib.auth import login
from django.contrib.auth.decorators import login_not_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from brainpint_platform.accounts.forms import SignUpForm


@login_not_required
@require_http_methods(["GET", "POST"])
def sign_up(request: HttpRequest) -> HttpResponse:
    """Show the sign-up form, and on a valid POST create the account.

    A new host is signed in straight away, so they land on their home
    page rather than being asked to sign in again. Someone already
    signed in is sent to their home page.

    Args:
        request (HttpRequest): A GET to show the form, or a POST with
            the form's fields.

    Returns:
        HttpResponse: The form (again, with errors, after an invalid
            POST), or a redirect to the host's home page.
    """
    if request.user.is_authenticated:
        return redirect("accounts:home")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect("accounts:home")
    return render(request, "accounts/sign_up.html", {"form": form})


def home(request: HttpRequest) -> HttpResponse:
    """Show the signed-in host's home page.

    It is a placeholder for now: the quiz builder (BP-012) and game
    history (BP-037) will fill it. It needs no decorator to be
    private: `LoginRequiredMiddleware` sends visitors to sign in.

    Args:
        request (HttpRequest): The request from a signed-in host.

    Returns:
        HttpResponse: The home page.
    """
    return render(request, "accounts/home.html")
