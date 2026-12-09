"""Download the Open Trivia Database snapshot kept in the repo.

Run it rarely, by hand, to refresh the snapshot; then review the diff
and commit it. Seeding the database reads the snapshot and doesn't
need this command or the network.
"""

from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandParser
from django.utils import timezone

from brainpint_platform.questions import opentdb


class Command(BaseCommand):
    """Download each category's questions into a JSON file.

    Attributes:
        help (str): The description `manage.py help` shows.
        client (opentdb.Client): Calls the API; tests replace it with
            one that doesn't use the network.
    """

    help = "Download Open Trivia Database questions into the repo's snapshot files."
    client = opentdb.Client()

    def add_arguments(self, parser: CommandParser) -> None:
        """Add the command's options.

        Args:
            parser (CommandParser): The command's argument parser.
        """
        parser.add_argument(
            "--output-dir",
            type=Path,
            default=opentdb.DATA_DIR,
            help="Where to write the files (default: the snapshot in the repo).",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        """Download every category and write its file.

        Args:
            *args (Any): Unused positional arguments.
            **options (Any): The parsed options; `output_dir` is used.
        """
        directory: Path = options["output_dir"]
        today = timezone.localdate()
        token = self.client.token()
        for category in opentdb.CATEGORIES:
            questions, total = self.client.questions(category, token)
            path = opentdb.write_snapshot(category, questions, directory, today)
            line = f"{category.name}: {len(questions)} questions to {path.name}"
            if len(questions) < total:
                self.stdout.write(self.style.WARNING(f"{line} (the API listed {total})"))
            else:
                self.stdout.write(self.style.SUCCESS(line))
