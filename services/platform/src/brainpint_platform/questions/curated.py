"""Import the Open Trivia Database snapshot as curated packs.

Each pack belongs to no organisation, so every host can use it, and
carries the source and licence for the credits page. The questions
are published straight away: OpenTDB checks submissions before it
lists them, and a wrong one can be sent back to draft on its own.

Running the import again adds only questions it doesn't have yet. It
knows a question by its `external_id`: "opentdb:" and a fingerprint of
the text as OpenTDB wrote it. Editing a question here leaves that ID
alone, so a corrected question isn't imported a second time.
"""

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from django.db import transaction
from django.utils import timezone

from brainpint_platform.questions import opentdb
from brainpint_platform.questions.models import (
    TRUE_FALSE_TEXTS,
    Category,
    Option,
    Pack,
    Question,
)

# The longest prompt and option text the models allow.
MAX_PROMPT = Question._meta.get_field("prompt").max_length or 300
MAX_OPTION = Option._meta.get_field("text").max_length or 200


@dataclass(frozen=True)
class PackPlan:
    """One curated pack and the snapshot files that fill it.

    Attributes:
        title (str): The pack's title, which also finds it again on
            the next run.
        description (str): What the pack covers.
        category_slug (str): The slug of our category its questions
            go in.
        files (tuple[str, ...]): The snapshot files to read, without
            ".json".
    """

    title: str
    description: str
    category_slug: str
    files: tuple[str, ...]


# Our four categories, filled from OpenTDB's. Culture takes its arts,
# books, and musicals and theatre questions.
PACKS = (
    PackPlan(
        "Open Trivia DB: Sports",
        "Sports questions from the Open Trivia Database.",
        "sports",
        ("sports",),
    ),
    PackPlan(
        "Open Trivia DB: Music",
        "Music questions from the Open Trivia Database.",
        "music",
        ("music",),
    ),
    PackPlan(
        "Open Trivia DB: Film",
        "Film questions from the Open Trivia Database.",
        "film",
        ("film",),
    ),
    PackPlan(
        "Open Trivia DB: Arts, books and stage",
        "Art, books, and musicals and theatre questions from the Open Trivia Database.",
        "culture",
        ("art", "books", "musicals-and-theatres"),
    ),
)


@dataclass
class PackReport:
    """What the import did for one pack.

    Attributes:
        title (str): The pack's title.
        added (int): Questions added on this run.
        already_had (int): Questions skipped because an earlier run (or
            another file) added them.
        skipped (Counter[str]): Questions that couldn't be imported,
            counted by reason.
    """

    title: str
    added: int = 0
    already_had: int = 0
    skipped: Counter[str] = field(default_factory=Counter)


def tidy(text: str) -> str:
    """Trim a text and squeeze runs of spaces into one.

    Args:
        text (str): The text as OpenTDB wrote it.

    Returns:
        str: The text with single spaces and no space at either end.
    """
    return " ".join(text.split())


def fingerprint(question_text: str) -> str:
    """Give an OpenTDB question its stable external ID.

    OpenTDB's questions have no IDs of their own, so the ID is a
    SHA-256 hash of the tidied question text.

    Args:
        question_text (str): The question as OpenTDB wrote it.

    Returns:
        str: "opentdb:" and 64 hexadecimal characters.
    """
    digest = hashlib.sha256(tidy(question_text).encode("utf-8")).hexdigest()
    return f"opentdb:{digest}"


def answers_in_order(raw: dict[str, Any], external_id: str) -> list[tuple[str, bool]]:
    """Put a question's answers in the order hosts and players see.

    True or false questions show True first. Other questions mix the
    right answer in with the wrong ones, in an order that comes from
    the question's ID, so every run gives the same order and the right
    answer isn't always in the same place.

    Args:
        raw (dict[str, Any]): The question from the snapshot.
        external_id (str): Its fingerprint, from `fingerprint()`.

    Returns:
        list[tuple[str, bool]]: Each answer's tidied text, and whether
            it is the right one.
    """
    correct = tidy(raw["correct_answer"])
    answers = [(correct, True), *((tidy(text), False) for text in raw["incorrect_answers"])]
    if raw["type"] == "boolean":
        return sorted(answers, key=lambda answer: TRUE_FALSE_TEXTS.index(answer[0]))
    return sorted(
        answers,
        key=lambda answer: hashlib.sha256(f"{external_id}{answer[0]}".encode()).hexdigest(),
    )


def problem(raw: dict[str, Any]) -> str | None:
    """Say why a question from the snapshot can't be imported, if so.

    These match `Question.problems()` and the field lengths, so every
    imported question is fit to publish.

    Args:
        raw (dict[str, Any]): The question from the snapshot.

    Returns:
        str | None: A short reason, or None when it can be imported.
    """
    texts = [tidy(raw["correct_answer"]), *(tidy(text) for text in raw["incorrect_answers"])]
    if raw["type"] not in ("multiple", "boolean"):
        return "unknown question type"
    if len(tidy(raw["question"])) > MAX_PROMPT:
        return "question too long"
    if raw["type"] == "boolean" and sorted(texts) != sorted(TRUE_FALSE_TEXTS):
        return "true or false answers aren't True and False"
    if not 2 <= len(texts) <= 4:
        return "not 2 to 4 answers"
    if not all(texts):
        return "an empty answer"
    if any(len(text) > MAX_OPTION for text in texts):
        return "answer too long"
    if len({text.casefold() for text in texts}) != len(texts):
        return "two answers the same"
    return None


def read_snapshot(data_dir: Path, name: str) -> list[dict[str, Any]]:
    """Read the questions from one snapshot file.

    Args:
        data_dir (Path): The folder of snapshot files.
        name (str): The file's name, without ".json".

    Returns:
        list[dict[str, Any]]: The file's questions.
    """
    snapshot = json.loads((data_dir / f"{name}.json").read_text(encoding="utf-8"))
    questions: list[dict[str, Any]] = snapshot["questions"]
    return questions


def seed_pack(plan: PackPlan, data_dir: Path, now: datetime, seen: set[str]) -> PackReport:
    """Create or update one pack and add its new questions.

    Args:
        plan (PackPlan): The pack to fill.
        data_dir (Path): The folder of snapshot files.
        now (datetime): The publication time for new questions.
        seen (set[str]): External IDs already handled on this run,
            shared between packs; updated here.

    Returns:
        PackReport: What was added and skipped.
    """
    category = Category.objects.get(slug=plan.category_slug)
    pack, _ = Pack.objects.update_or_create(
        organisation=None,
        title=plan.title,
        defaults={
            "description": plan.description,
            "source_name": opentdb.SOURCE_NAME,
            "source_url": opentdb.SOURCE_URL,
            "licence_name": opentdb.LICENCE_NAME,
            "licence_url": opentdb.LICENCE_URL,
        },
    )
    raws = [raw for name in plan.files for raw in read_snapshot(data_dir, name)]
    existing = set(
        Question.objects.filter(
            external_id__in=[fingerprint(raw["question"]) for raw in raws]
        ).values_list("external_id", flat=True)
    )
    report = PackReport(plan.title)
    questions: list[Question] = []
    options: list[Option] = []
    for raw in raws:
        external_id = fingerprint(raw["question"])
        if external_id in existing or external_id in seen:
            report.already_had += 1
            continue
        reason = problem(raw)
        if reason:
            report.skipped[reason] += 1
            continue
        seen.add(external_id)
        question = Question(
            pack=pack,
            kind=(
                Question.Kind.TRUE_FALSE
                if raw["type"] == "boolean"
                else Question.Kind.MULTIPLE_CHOICE
            ),
            prompt=tidy(raw["question"]),
            category=category,
            source=Question.Source.CURATED,
            status=Question.Status.PUBLISHED,
            published_at=now,
            external_id=external_id,
        )
        questions.append(question)
        options.extend(
            Option(question=question, text=text, position=position, is_correct=is_correct)
            for position, (text, is_correct) in enumerate(
                answers_in_order(raw, external_id), start=1
            )
        )
    # PostgreSQL returns the new IDs, which the options then point to.
    Question.objects.bulk_create(questions)
    Option.objects.bulk_create(options)
    report.added = len(questions)
    return report


def seed(data_dir: Path = opentdb.DATA_DIR) -> list[PackReport]:
    """Import every curated pack from the snapshot, all or nothing.

    Args:
        data_dir (Path): The folder of snapshot files.

    Returns:
        list[PackReport]: One report per pack, in `PACKS` order.
    """
    now = timezone.now()
    seen: set[str] = set()
    with transaction.atomic():
        return [seed_pack(plan, data_dir, now, seen) for plan in PACKS]
