"""Django app configuration for games."""

from django.apps import AppConfig


class GamesConfig(AppConfig):
    """Registers the games app with Django.

    Attributes:
        name (str): The app's full Python path, which Django imports.
        label (str): The short name used in migrations and table names
            ("games_game").
        verbose_name (str): The heading shown in the Django admin.
    """

    name = "brainpint_platform.games"
    label = "games"
    verbose_name = "Games"
