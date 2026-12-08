"""Tests for data migration 0002, which adds the first categories.

The test winds the question bank back to 0001, where there are no
categories, then runs 0002 forwards and backwards.
"""

from collections.abc import Callable
from typing import Any

import pytest
from django.db.models import ProtectedError

# The type of the `migrate_to` fixture in conftest.py, which test
# modules can't import.
type MigrateTo = Callable[[list[tuple[str, str]]], Any]

BEFORE = [("questions", "0001_initial")]
AFTER = [("questions", "0002_seed_categories")]


def slugs(apps: Any) -> list[str]:
    """List the categories' slugs, alphabetically.

    Args:
        apps (Any): The app registry at some migration.

    Returns:
        list[str]: The slugs.
    """
    category_model = apps.get_model("questions", "Category")
    return sorted(category_model.objects.values_list("slug", flat=True))


def test_0002_adds_the_four_categories_without_duplicating_any(migrate_to: MigrateTo) -> None:
    """Sports, culture, music and film are added; an existing one stays.

    Args:
        migrate_to (MigrateTo): Moves the database between
            migrations, and back to the newest afterwards.
    """
    old_apps = migrate_to(BEFORE)
    old_apps.get_model("questions", "Category").objects.create(slug="music", name="Pop music")

    new_apps = migrate_to(AFTER)

    assert slugs(new_apps) == ["culture", "film", "music", "sports"]
    music = new_apps.get_model("questions", "Category").objects.get(slug="music")
    assert music.name == "Pop music"


def test_0002_can_be_reversed(migrate_to: MigrateTo) -> None:
    """Going back to 0001 removes the four categories.

    Args:
        migrate_to (MigrateTo): Moves the database between
            migrations, and back to the newest afterwards.
    """
    migrate_to(AFTER)

    assert slugs(migrate_to(BEFORE)) == []


def test_0002_is_not_reversed_while_questions_use_its_categories(
    migrate_to: MigrateTo,
) -> None:
    """A category with questions protects itself, even from a rollback.

    Args:
        migrate_to (MigrateTo): Moves the database between
            migrations, and back to the newest afterwards.
    """
    migrate_to(BEFORE)
    apps = migrate_to(AFTER)
    pack = apps.get_model("questions", "Pack").objects.create(title="Nineties Pop")
    apps.get_model("questions", "Question").objects.create(
        pack=pack,
        category=apps.get_model("questions", "Category").objects.get(slug="music"),
        prompt="Q?",
        source="curated",
    )

    with pytest.raises(ProtectedError):
        migrate_to(BEFORE)
