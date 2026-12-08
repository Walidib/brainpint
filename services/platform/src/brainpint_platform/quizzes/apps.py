"""Django app configuration for quizzes."""

from django.apps import AppConfig


class QuizzesConfig(AppConfig):
    """Registers the quizzes app with Django.

    Attributes:
        name (str): The app's full Python path, which Django imports.
        label (str): The short name used in migrations and table names
            ("quizzes_quiz").
        verbose_name (str): The heading shown in the Django admin.
    """

    name = "brainpint_platform.quizzes"
    label = "quizzes"
    verbose_name = "Quizzes"
