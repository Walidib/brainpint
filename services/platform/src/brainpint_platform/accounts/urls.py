"""URL routes for host accounts, under the "accounts" namespace."""

from django.contrib.auth import views as auth_views
from django.urls import path

from brainpint_platform.accounts import views

app_name = "accounts"

urlpatterns = [
    path("", views.home, name="home"),
    path("accounts/sign-up/", views.sign_up, name="sign_up"),
    path(
        "accounts/sign-in/",
        auth_views.LoginView.as_view(
            template_name="accounts/sign_in.html", redirect_authenticated_user=True
        ),
        name="sign_in",
    ),
    path("accounts/sign-out/", auth_views.LogoutView.as_view(), name="sign_out"),
]
