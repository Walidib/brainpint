"""Django app configuration for the question bank."""

from django.apps import AppConfig


class QuestionsConfig(AppConfig):
    """Registers the question bank app with Django.

    Attributes:
        name (str): The app's full Python path, which Django imports.
        label (str): The short name used in migrations, permissions
            ("questions.publish_question") and table names
            ("questions_question").
        verbose_name (str): The heading shown in the Django admin.
    """

    name = "brainpint_platform.questions"
    label = "questions"
    verbose_name = "Question bank"
