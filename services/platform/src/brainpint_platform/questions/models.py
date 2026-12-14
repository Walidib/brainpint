"""Models for the question bank.

Questions live in packs. A pack either belongs to one organisation,
whose hosts wrote it and alone can use it, or to no organisation, which
makes it a curated pack that every host can use. Each question has a
category (sports, music and so on) for rounds, and any number of tags
for finding it again.
"""

from typing import ClassVar

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from brainpint_platform.accounts.models import Organisation

# The two options of a true or false question, in display order.
TRUE_FALSE_TEXTS = ("True", "False")


class Category(models.Model):
    """A subject that a round of a quiz can be about, such as "Music".

    The list is short and edited by staff in the admin, so a round's
    category always means the same thing across packs.

    Attributes:
        name (str): The name shown to hosts and players.
        slug (str): A short, stable name for URLs and for code, such
            as "music"; it doesn't change when the name is reworded.
    """

    name = models.CharField(max_length=50, unique=True)
    slug = models.SlugField(max_length=50, unique=True)

    class Meta:
        """Display options for categories.

        Attributes:
            ordering (list[str]): Alphabetical, in lists and menus.
            verbose_name_plural (str): "categories", not the
                "categorys" Django would make.
        """

        ordering: ClassVar[list[str]] = ["name"]
        verbose_name_plural = "categories"

    def __str__(self) -> str:
        """Show the category as its name.

        Returns:
            str: The name.
        """
        return self.name


class Tag(models.Model):
    """A free label for finding questions, such as "1990s" or "Beatles".

    Unlike categories, anyone writing questions can add tags.

    Attributes:
        name (str): The tag, unique without regard to case, so "beatles"
            and "Beatles" can't both exist.
    """

    name = models.CharField(max_length=50)

    class Meta:
        """Database options for tags.

        Attributes:
            ordering (list[str]): Alphabetical, in lists and menus.
            constraints (list[models.BaseConstraint]): One tag per
                name, without regard to case.
        """

        ordering: ClassVar[list[str]] = ["name"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(Lower("name"), name="questions_tag_name_ci_unique"),
        ]

    def __str__(self) -> str:
        """Show the tag as its name.

        Returns:
            str: The name.
        """
        return self.name


class Pack(models.Model):
    """A named group of questions, such as "Nineties Pop".

    Attributes:
        title (str): The name shown to hosts when they build a quiz.
        description (str): What the pack covers; may be empty.
        organisation (Organisation | None): The organisation whose
            hosts wrote the pack and alone can use it, or None for a
            curated pack that every host can use. Deleting the
            organisation deletes its packs.
        created_by (User | None): Who made the pack, kept for the
            record; None once that account is deleted.
        created_at (datetime): When the pack was made.
        updated_at (datetime): When the pack itself was last changed.
        source_name (str): Where the questions came from, such as
            "Open Trivia Database"; empty for packs written here.
        source_url (str): The source's web address, for the credit.
        licence_name (str): The licence the questions are under, such
            as "CC BY-SA 4.0"; required when there is a source.
        licence_url (str): The licence's web address; required when
            there is a source.
    """

    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    organisation = models.ForeignKey(
        Organisation,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="packs",
        help_text="Leave empty for a curated pack that every host can use.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="packs_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    source_name = models.CharField(
        max_length=100,
        blank=True,
        help_text="Where the questions came from. Leave empty for questions written here.",
    )
    source_url = models.URLField(blank=True)
    licence_name = models.CharField(max_length=100, blank=True)
    licence_url = models.URLField(blank=True)

    class Meta:
        """Database rules for packs.

        Attributes:
            constraints (list[models.BaseConstraint]): A pack with a
                source names its licence and links to it, so the site
                can always credit it.
        """

        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=Q(source_name="") | (~Q(licence_name="") & ~Q(licence_url="")),
                name="questions_pack_source_has_licence",
            ),
        ]

    def __str__(self) -> str:
        """Show the pack as its title.

        Returns:
            str: The title.
        """
        return self.title

    @property
    def is_curated(self) -> bool:
        """Say whether this is a curated pack that every host can use.

        Returns:
            bool: True when the pack belongs to no organisation.
        """
        return self.organisation_id is None


class QuestionQuerySet(models.QuerySet["Question"]):
    """Ways of narrowing down questions, used as `Question.objects`."""

    def published(self) -> QuestionQuerySet:
        """Keep only published questions.

        Returns:
            QuestionQuerySet: The published questions.
        """
        return self.filter(status=Question.Status.PUBLISHED)

    def usable_by(self, organisation: Organisation) -> QuestionQuerySet:
        """Keep the questions an organisation's hosts may put in a quiz.

        That is every published question in a curated pack or in one
        of the organisation's own packs. Drafts, questions in review
        and other organisations' questions are left out. The quiz
        builder (BP-012) must choose questions only from this.

        Args:
            organisation (Organisation): The organisation building the
                quiz.

        Returns:
            QuestionQuerySet: The questions it may use.
        """
        return self.published().filter(
            Q(pack__organisation__isnull=True) | Q(pack__organisation=organisation)
        )


class Question(models.Model):
    """One quiz question, with its options stored as `Option` rows.

    Each question moves through its own workflow: it is written as a
    draft, sent for review, then published. Only published questions
    can be used in a quiz. The field names match the game snapshot in
    `docs/game-core.md`, so a question can be frozen into a game as is.

    Attributes:
        pack (Pack): The pack it belongs to, which decides who can use
            it. Deleting the pack deletes its questions.
        kind (str): "multiple_choice" (two to four options) or
            "true_false" (the options True and False).
        prompt (str): The question text, read out as is by screen
            readers.
        category (Category): The subject, used to build rounds. A
            category with questions can't be deleted.
        tags (ManyRelatedManager[Tag]): Free labels for finding it.
        source (str): Where it came from: "curated", "host" or "ai".
        status (str): "draft", "review" or "published".
        seconds (int | None): Time allowed for this question, overriding
            the game's default; None to use the default.
        created_by (User | None): Who wrote it, kept for the record.
        created_at (datetime): When it was written.
        updated_at (datetime): When it was last changed.
        published_at (datetime | None): When it was published; set only
            while it is published.
        external_id (str): The question's identity at its source, such
            as "opentdb:" and a fingerprint of the original text, so an
            import can tell which questions it already has; empty for
            questions written here.
    """

    class Kind(models.TextChoices):
        """The kinds of question the game core can check.

        Attributes:
            MULTIPLE_CHOICE (str): Two to four options, one correct.
            TRUE_FALSE (str): The options True and False.
        """

        MULTIPLE_CHOICE = "multiple_choice", "Multiple choice"
        TRUE_FALSE = "true_false", "True or false"

    class Source(models.TextChoices):
        """Where a question came from.

        Attributes:
            CURATED (str): Written or imported by brainpint staff.
            HOST (str): Written by a host for their organisation.
            AI (str): Generated by the question generator.
        """

        CURATED = "curated", "Curated"
        HOST = "host", "Host-written"
        AI = "ai", "AI-generated"

    class Status(models.TextChoices):
        """The steps of the review workflow.

        Attributes:
            DRAFT (str): Being written; may be incomplete.
            REVIEW (str): Complete and waiting for a reviewer.
            PUBLISHED (str): Approved, and usable in quizzes.
        """

        DRAFT = "draft", "Draft"
        REVIEW = "review", "In review"
        PUBLISHED = "published", "Published"

    pack = models.ForeignKey(Pack, on_delete=models.CASCADE, related_name="questions")
    kind = models.CharField(max_length=20, choices=Kind, default=Kind.MULTIPLE_CHOICE)
    prompt = models.CharField(max_length=300)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="questions")
    tags = models.ManyToManyField(Tag, blank=True, related_name="questions")
    source = models.CharField(max_length=10, choices=Source)
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT)
    seconds = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(10), MaxValueValidator(120)],
        help_text="10 to 120. Leave empty to use the game's time per question.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="questions_written",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    published_at = models.DateTimeField(null=True, blank=True)
    external_id = models.CharField(max_length=100, blank=True, default="")

    objects = QuestionQuerySet.as_manager()

    class Meta:
        """Database rules and permissions for questions.

        Attributes:
            constraints (list[models.BaseConstraint]): Kind, source and
                status hold only their listed values; seconds is empty
                or 10 to 120; published_at is set exactly when the
                question is published; an external ID, when there is
                one, belongs to one question only.
            permissions (tuple[tuple[str, str], ...]): The extra
                permission "publish_question", for reviewers.
        """

        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=Q(kind__in=["multiple_choice", "true_false"]),
                name="questions_question_kind_valid",
            ),
            models.CheckConstraint(
                condition=Q(source__in=["curated", "host", "ai"]),
                name="questions_question_source_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["draft", "review", "published"]),
                name="questions_question_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(seconds__isnull=True) | Q(seconds__gte=10, seconds__lte=120),
                name="questions_question_seconds_range",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="published", published_at__isnull=False)
                    | (~Q(status="published") & Q(published_at__isnull=True))
                ),
                name="questions_question_published_at_matches_status",
            ),
            models.UniqueConstraint(
                fields=["external_id"],
                condition=~Q(external_id=""),
                name="questions_question_external_id_unique",
            ),
        ]
        permissions = (("publish_question", "Can publish questions"),)

    def __str__(self) -> str:
        """Show the question as the start of its prompt.

        Returns:
            str: The prompt, cut to 60 characters with an ellipsis.
        """
        if len(self.prompt) <= 60:
            return self.prompt
        return self.prompt[:59] + "\N{HORIZONTAL ELLIPSIS}"

    def problems(self) -> list[str]:
        """List what stops this question being reviewed or published.

        A draft may be incomplete; these rules apply from review on.
        They cover the rules about several options together, which the
        database can't check. Reads `self.options.all()`, so a
        `prefetch_related("options")` avoids a query per question.

        Returns:
            list[str]: One sentence per problem; empty when the question
            is ready.
        """
        options = list(self.options.all())
        texts = [option.text.strip() for option in options]
        found: list[str] = []
        if not self.prompt.strip():
            found.append("Write the question.")
        if self.kind == self.Kind.TRUE_FALSE:
            if sorted(text.casefold() for text in texts) != ["false", "true"]:
                found.append("A true or false question needs the options True and False.")
        elif not 2 <= len(options) <= 4:
            found.append("A multiple choice question needs 2 to 4 options.")
        if any(not text for text in texts):
            found.append("Every option needs some text.")
        if len({text.casefold() for text in texts}) != len(texts):
            found.append("Two options say the same thing.")
        if sum(option.is_correct for option in options) != 1:
            found.append("Mark exactly one option as correct.")
        return found

    def submit_for_review(self) -> None:
        """Send a finished draft for review.

        Raises:
            ValidationError: If the question isn't a draft, or has
                problems (each listed in the error).
        """
        self._require_no_problems()
        self._move(to=self.Status.REVIEW, allowed_from=(self.Status.DRAFT,))

    def publish(self) -> None:
        """Publish a reviewed question, so quizzes can use it.

        Whether the person asking may publish is checked by the caller,
        with the "questions.publish_question" permission.

        Raises:
            ValidationError: If the question isn't in review, or has
                problems (each listed in the error).
        """
        self._require_no_problems()
        self._move(to=self.Status.PUBLISHED, allowed_from=(self.Status.REVIEW,))

    def return_to_draft(self) -> None:
        """Send a question in review, or a published one, back to draft.

        Used when a reviewer wants changes, or when a published
        question turns out to be wrong. Quizzes already started keep
        their own frozen copy, so they are not affected.

        Raises:
            ValidationError: If the question is already a draft.
        """
        self._move(to=self.Status.DRAFT, allowed_from=(self.Status.REVIEW, self.Status.PUBLISHED))

    def _require_no_problems(self) -> None:
        """Refuse to go on while the question has problems.

        Raises:
            ValidationError: Listing every problem, with the code
                "question_has_problems".
        """
        found = self.problems()
        if found:
            # A ValidationError made from a list of plain strings drops
            # the code, so each problem is wrapped in its own error.
            raise ValidationError(
                [ValidationError(problem, code="question_has_problems") for problem in found]
            )

    def _move(self, to: Question.Status, allowed_from: tuple[Question.Status, ...]) -> None:
        """Change the status in one guarded UPDATE, then refresh self.

        The UPDATE only matches while the row's status is still one of
        `allowed_from`, so if two reviewers act at once, only the first
        one's change is made and the second is refused, rather than
        both seeming to succeed.

        Args:
            to (Question.Status): The new status.
            allowed_from (tuple[Question.Status, ...]): The statuses the
                question may move from.

        Raises:
            ValidationError: If the question's status in the database
                isn't one of `allowed_from`, with the code
                "invalid_status_change".
        """
        now = timezone.now()
        published_at = now if to == self.Status.PUBLISHED else None
        changed = (
            type(self)
            .objects.filter(pk=self.pk, status__in=allowed_from)
            .update(status=to, published_at=published_at, updated_at=now)
        )
        self.refresh_from_db(fields=["status", "published_at", "updated_at"])
        if not changed:
            raise ValidationError(
                "A %(current)s question can't be moved to %(to)s.",
                code="invalid_status_change",
                params={"current": self.get_status_display().lower(), "to": to.label.lower()},
            )


class Option(models.Model):
    """One answer a player can choose for a question.

    Attributes:
        question (Question): The question it answers. Deleting the
            question deletes its options.
        text (str): The answer as shown and read out.
        position (int): 1 to 4, its place in the list; players see it
            as A to D.
        is_correct (bool): Whether this is the right answer. A question
            has at most one, which the database checks; that it has
            exactly one is checked before review.
    """

    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="options")
    text = models.CharField(max_length=200)
    position = models.PositiveSmallIntegerField()
    is_correct = models.BooleanField(default=False)

    class Meta:
        """Database rules for options.

        Attributes:
            ordering (list[str]): In display order.
            constraints (list[models.BaseConstraint]): Positions 1 to
                4, each used once per question (checked at commit, so
                two options can swap places); at most one correct
                option per question.
        """

        ordering: ClassVar[list[str]] = ["position"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=Q(position__gte=1, position__lte=4),
                name="questions_option_position_range",
            ),
            models.UniqueConstraint(
                fields=["question", "position"],
                name="questions_option_position_unique",
                deferrable=models.Deferrable.DEFERRED,
            ),
            models.UniqueConstraint(
                fields=["question"],
                condition=Q(is_correct=True),
                name="questions_option_one_correct",
            ),
        ]

    def __str__(self) -> str:
        """Show the option as its text.

        Returns:
            str: The text.
        """
        return self.text
