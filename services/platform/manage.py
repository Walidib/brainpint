#!/usr/bin/env python
"""Django's command-line utility for the platform.

For example: uv run services/platform/manage.py migrate
"""

import os
import sys


def main() -> None:
    """Run the Django management command named in the arguments.

    Reads the command and its options from `sys.argv`, so
    `manage.py migrate --plan` runs `migrate` with `--plan`.

    Raises:
        SystemExit: When the command is unknown or fails.
    """
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "brainpint_platform.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
