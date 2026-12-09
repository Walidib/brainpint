"""Import the curated packs from the Open Trivia Database snapshot."""

from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from brainpint_platform.questions import curated, opentdb
from brainpint_platform.questions.models import Category


class Command(BaseCommand):
    """Create the curated packs and add any questions they lack.

    Safe to run again: questions already imported are left alone.

    Attributes:
        help (str): The description `manage.py help` shows.
    """

    help = "Import the curated question packs from the Open Trivia Database snapshot."

    def add_arguments(self, parser: CommandParser) -> None:
        """Add the command's options.

        Args:
            parser (CommandParser): The command's argument parser.
        """
        parser.add_argument(
            "--data-dir",
            type=Path,
            default=opentdb.DATA_DIR,
            help="The folder of snapshot files (default: the one in the repo).",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        """Run the import and print what it did for each pack.

        Args:
            *args (Any): Unused positional arguments.
            **options (Any): The parsed options; `data_dir` is used.

        Raises:
            CommandError: If a snapshot file or a category is missing;
                nothing is imported then.
        """
        try:
            reports = curated.seed(options["data_dir"])
        except FileNotFoundError as error:
            raise CommandError(f"Snapshot file missing: {error.filename}") from error
        except Category.DoesNotExist as error:
            raise CommandError("A category is missing; run `manage.py migrate` first.") from error
        for report in reports:
            self.stdout.write(
                self.style.SUCCESS(
                    f"{report.title}: {report.added} added, {report.already_had} already there,"
                    f" {report.skipped.total()} skipped"
                )
            )
            for reason, count in sorted(report.skipped.items()):
                self.stdout.write(f"  skipped {count}: {reason}")
