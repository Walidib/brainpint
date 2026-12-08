"""Move each host's organisation from a foreign key to a membership.

Django generated this migration with the old `User.organisation`
column removed first, which would have thrown away every host's
organisation. It was reordered by hand: create the membership table,
copy each host's organisation into it, and only then drop the column.
"""

from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.migrations.state import StateApps


def copy_organisations_to_memberships(
    apps: StateApps, schema_editor: BaseDatabaseSchemaEditor
) -> None:
    """Give each host with an organisation an owner membership of it.

    Until now sign-up made each host the only person in their
    organisation, so they are its owner.

    Args:
        apps (StateApps): The models as they were at this point in the
            migrations, not as they are in models.py today.
        schema_editor (BaseDatabaseSchemaEditor): Unused; Django
            passes it to every data migration.
    """
    user_model: Any = apps.get_model("accounts", "User")
    membership_model: Any = apps.get_model("accounts", "Membership")
    membership_model.objects.bulk_create(
        membership_model(user_id=user.pk, organisation_id=user.organisation_id, role="owner")
        for user in user_model.objects.exclude(organisation=None)
    )


def copy_memberships_back(apps: StateApps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Undo the copy: put each membership back in the user's column.

    This runs when the migration is reversed
    (`manage.py migrate accounts 0001`).

    Args:
        apps (StateApps): The models as they were at this point in the
            migrations.
        schema_editor (BaseDatabaseSchemaEditor): Unused.
    """
    user_model: Any = apps.get_model("accounts", "User")
    membership_model: Any = apps.get_model("accounts", "Membership")
    for membership in membership_model.objects.all():
        user_model.objects.filter(pk=membership.user_id).update(
            organisation_id=membership.organisation_id
        )


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        # 1. The new table, next to the old column.
        migrations.CreateModel(
            name="Membership",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "role",
                    models.CharField(
                        choices=[("owner", "Owner"), ("host", "Host")],
                        default="host",
                        max_length=10,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "organisation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="memberships",
                        to="accounts.organisation",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="memberships",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="membership",
            constraint=models.UniqueConstraint(
                fields=("user", "organisation"), name="accounts_membership_unique"
            ),
        ),
        migrations.AddConstraint(
            model_name="membership",
            constraint=models.UniqueConstraint(
                fields=("user",), name="accounts_membership_one_org_per_user"
            ),
        ),
        # 2. Copy the data across, with a way back.
        migrations.RunPython(copy_organisations_to_memberships, copy_memberships_back),
        # 3. Only now drop the old column, and declare the new link.
        migrations.RemoveField(
            model_name="user",
            name="organisation",
        ),
        migrations.AddField(
            model_name="user",
            name="organisations",
            field=models.ManyToManyField(
                blank=True,
                related_name="hosts",
                through="accounts.Membership",
                to="accounts.organisation",
            ),
        ),
    ]
