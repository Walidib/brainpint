"""Django app configuration for host accounts."""

from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """Registers the accounts app with Django.

    Attributes:
        name (str): The app's full Python path, which Django imports.
        label (str): The short name used in `AUTH_USER_MODEL`, in
            migrations and in database table names ("accounts_user").
        verbose_name (str): The heading shown in the Django admin.
    """

    name = "brainpint_platform.accounts"
    label = "accounts"
    verbose_name = "Host accounts"
