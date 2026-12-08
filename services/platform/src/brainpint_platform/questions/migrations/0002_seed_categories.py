"""Add the first four categories: sports, culture, music and film.

They are data, not schema, so they are added here rather than in
models.py; staff can add more in the admin (BP-133).
"""

from typing import Any

from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.migrations.state import StateApps

# Slug and name of each category, in the order they were agreed.
CATEGORIES = (
    ("sports", "Sports"),
    ("culture", "Culture"),
    ("music", "Music"),
    ("film", "Film"),
)


def add_categories(apps: StateApps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Add each category unless one with its slug already exists.

    Args:
        apps (StateApps): The models as they were at this point in the
            migrations, not as they are in models.py today.
        schema_editor (BaseDatabaseSchemaEditor): Unused; Django
            passes it to every data migration.
    """
    category_model: Any = apps.get_model("questions", "Category")
    for slug, name in CATEGORIES:
        category_model.objects.get_or_create(slug=slug, defaults={"name": name})


def remove_categories(apps: StateApps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Undo the seed: delete the four categories.

    This runs when the migration is reversed
    (`manage.py migrate questions 0001`). It fails, deliberately, if
    any question still uses one of them, because questions protect
    their category.

    Args:
        apps (StateApps): The models as they were at this point in the
            migrations.
        schema_editor (BaseDatabaseSchemaEditor): Unused.
    """
    category_model: Any = apps.get_model("questions", "Category")
    category_model.objects.filter(slug__in=[slug for slug, _ in CATEGORIES]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("questions", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(add_categories, remove_categories),
    ]
