"""Models for quizzes.

A quiz is what a host prepares before a game: a title, the time per
question, and rounds played in order. Each round has one category, or
none for a mixed bag, and an ordered list of questions taken from the
question bank. Starting a game (BP-030) freezes a copy of the quiz, so
editing a quiz later never changes a game already played.

A quiz belongs to an organisation, like everything a host makes, so it
stays when a host leaves.
"""

from typing import ClassVar

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from brainpint_platform.accounts.models import Organisation
from brainpint_platform.questions.models import Category, Question

# The game core accepts 10 to 120 seconds per question.
MIN_SECONDS = 10
MAX_SECONDS = 120
DEFAULT_SECONDS = 30

# Limits that keep a quiz to an evening's length. They live in code,
# not the database, because plans (BP-080) may change them.
MAX_ROUNDS = 10
MAX_QUESTIONS_PER_ROUND = 20


class Quiz(models.Model):
    """A host's quiz: rounds of questions and the time to answer each.

    Attributes:
        organisation (Organisation): Whose quiz it is; only its hosts
            can see or change it. Deleting the organisation deletes
            its quizzes.
        title (str): The name hosts see, for example "Friday quiz".
        seconds_per_question (int): Time to answer each question, 10
            to 120, unless a question sets its own.
        created_by (User | None): Who made it, kept for the record.
        created_at (datetime): When it was made.
        updated_at (datetime): When its own fields last changed.
    """

    organisation = models.ForeignKey(
        Organisation, on_delete=models.CASCADE, related_name="quizzes"
    )
    title = models.CharField(max_length=100)
    seconds_per_question = models.PositiveSmallIntegerField(
        default=DEFAULT_SECONDS,
        validators=[MinValueValidator(MIN_SECONDS), MaxValueValidator(MAX_SECONDS)],
        help_text=f"{MIN_SECONDS} to {MAX_SECONDS} seconds.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="quizzes_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Database rules and ordering for quizzes.

        Attributes:
            verbose_name_plural (str): "quizzes", not "quizs".
            ordering (list[str]): Most recently changed first.
            constraints (list[models.BaseConstraint]): Seconds per
                question within the game core's range.
        """

        verbose_name_plural = "quizzes"
        ordering: ClassVar[list[str]] = ["-updated_at"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=Q(seconds_per_question__gte=MIN_SECONDS)
                & Q(seconds_per_question__lte=MAX_SECONDS),
                name="quizzes_quiz_seconds_range",
            ),
        ]

    def __str__(self) -> str:
        """Show the quiz as its title.

        Returns:
            str: The title.
        """
        return self.title

    def touch(self) -> None:
        """Mark the quiz as changed, so it moves to the top of the list.

        Called when its rounds or questions change, which doesn't save
        the quiz row itself.
        """
        self.save(update_fields=["updated_at"])

    def renumber_rounds(self) -> None:
        """Number the rounds 1, 2, 3... in their current order.

        Used after a round is removed. Call it inside a transaction:
        positions may clash until it ends, when PostgreSQL checks them.
        """
        for position, round_ in enumerate(self.rounds.order_by("position"), start=1):
            if round_.position != position:
                round_.position = position
                round_.save(update_fields=["position"])


class Round(models.Model):
    """One round of a quiz, about one category or a mixed bag.

    Attributes:
        quiz (Quiz): The quiz it is part of. Deleting the quiz deletes
            its rounds.
        position (int): Its place in the quiz, from 1.
        title (str): What players see when it starts, for example
            "Music"; may be empty, to use the category's name.
        category (Category | None): The subject of every question in
            the round, or None for a mixed bag. A category used by a
            round can't be deleted.
    """

    quiz = models.ForeignKey(Quiz, on_delete=models.CASCADE, related_name="rounds")
    position = models.PositiveSmallIntegerField()
    title = models.CharField(max_length=60, blank=True)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, null=True, blank=True, related_name="rounds"
    )

    class Meta:
        """Database rules and ordering for rounds.

        Attributes:
            ordering (list[str]): In playing order.
            constraints (list[models.BaseConstraint]): Positions from
                1, each used once per quiz; checked at commit, so two
                rounds can swap places.
        """

        ordering: ClassVar[list[str]] = ["position"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=Q(position__gte=1), name="quizzes_round_position_from_1"
            ),
            models.UniqueConstraint(
                fields=["quiz", "position"],
                name="quizzes_round_position_unique",
                deferrable=models.Deferrable.DEFERRED,
            ),
        ]

    def __str__(self) -> str:
        """Show the round as the title players will see.

        Returns:
            str: The title, else the category's name, else "Mixed bag".
        """
        return self.display_title

    @property
    def display_title(self) -> str:
        """Give the title players see when the round starts.

        Returns:
            str: The round's own title, else its category's name, else
                "Mixed bag".
        """
        if self.title:
            return self.title
        return self.category.name if self.category else "Mixed bag"

    def renumber_questions(self) -> None:
        """Number the round's questions 1, 2, 3... in their order.

        Used after questions are removed. Call it inside a transaction:
        positions may clash until it ends, when PostgreSQL checks them.
        """
        entries = self.round_questions.order_by("position")
        for position, entry in enumerate(entries, start=1):
            if entry.position != position:
                entry.position = position
                entry.save(update_fields=["position"])


class RoundQuestion(models.Model):
    """One question's place in a round.

    Attributes:
        round (Round): The round. Deleting the round removes it.
        question (Question): The question. Deleting the question (for
            example with its pack) removes it from the round.
        position (int): Its place in the round, from 1.
    """

    round = models.ForeignKey(Round, on_delete=models.CASCADE, related_name="round_questions")
    question = models.ForeignKey(
        Question, on_delete=models.CASCADE, related_name="round_questions"
    )
    position = models.PositiveSmallIntegerField()

    class Meta:
        """Database rules and ordering for a round's questions.

        Attributes:
            ordering (list[str]): In playing order.
            constraints (list[models.BaseConstraint]): Positions from
                1, each used once per round and checked at commit; a
                question at most once per round.
        """

        ordering: ClassVar[list[str]] = ["position"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=Q(position__gte=1), name="quizzes_roundquestion_position_from_1"
            ),
            models.UniqueConstraint(
                fields=["round", "position"],
                name="quizzes_roundquestion_position_unique",
                deferrable=models.Deferrable.DEFERRED,
            ),
            models.UniqueConstraint(
                fields=["round", "question"], name="quizzes_roundquestion_question_unique"
            ),
        ]

    def __str__(self) -> str:
        """Show the entry as its position and question.

        Returns:
            str: For example "3. Which band released Wonderwall?".
        """
        return f"{self.position}. {self.question}"
