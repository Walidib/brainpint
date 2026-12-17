"""The game core must stay free of frameworks and I/O (ADR 0002)."""

import ast
from pathlib import Path

import game_core

# Everything the package may import. All of it only works with values
# in memory. Think twice before adding to this list.
ALLOWED = {
    "collections",
    "dataclasses",
    "datetime",
    "enum",
    "game_core",
    "hashlib",
    "hmac",
    "json",
    "typing",
    "unicodedata",
}


def imported_by(source: str) -> set[str]:
    """List the packages some code imports.

    Args:
        source (str): Python source code.

    Returns:
        set[str]: Their top-level names, such as "collections".
    """
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            # A relative import has no name, and stays in the package.
            names.add(node.module if node.module and not node.level else "game_core")
    return {name.split(".")[0] for name in names}


def test_game_core_imports_no_framework_or_io() -> None:
    """Every file is checked, even one that nothing imports yet."""
    files = sorted(Path(game_core.__file__).parent.rglob("*.py"))
    assert len(files) > 10

    found = {file.name: imported_by(file.read_text()) - ALLOWED for file in files}

    assert {name: extra for name, extra in found.items() if extra} == {}


def test_the_check_notices_every_kind_of_import() -> None:
    """Including one hidden inside a function."""
    source = "import redis.asyncio\ndef f():\n    from django.db import models\nfrom . import x"

    assert imported_by(source) == {"redis", "django", "game_core"}
