"""Django admin pages for the question bank.

Staff write and review questions here. A question's status changes only
through the list's actions (submit for review, publish, return to
draft), never by editing a field, so every change goes through the
checks in `Question`. A question in review or published is read-only:
return it to draft to change it, then send it for review again.
"""

from typing import Any

from django import forms
from django.contrib import admin, messages
from django.db.models import Count, Q, QuerySet
from django.forms.models import BaseInlineFormSet
from django.http import HttpRequest

from brainpint_platform.questions.models import (
    TRUE_FALSE_TEXTS,
    Category,
    Option,
    Pack,
    Question,
    Tag,
)


class OwnerFilter(admin.SimpleListFilter):
    """Sidebar filter: curated packs, or packs owned by an organisation.

    Subclasses set `owner_path` to the lookup that leads to the
    organisation, so the same filter works on packs and on questions.

    Attributes:
        title (str): The filter's heading.
        parameter_name (str): The name used in the page's URL.
        owner_path (str): The lookup from the listed model to the
            owning organisation.
    """

    title = "owner"
    parameter_name = "owner"
    owner_path = "organisation"

    def lookups(
        self, request: HttpRequest, model_admin: admin.ModelAdmin[Any]
    ) -> list[tuple[str, str]]:
        """List the filter's choices.

        Args:
            request (HttpRequest): The admin request.
            model_admin (admin.ModelAdmin[Any]): The list's admin.

        Returns:
            list[tuple[str, str]]: Each choice's URL value and label.
        """
        return [("curated", "Curated"), ("organisation", "An organisation's own")]

    def queryset(self, request: HttpRequest, queryset: QuerySet[Any]) -> QuerySet[Any]:
        """Narrow the list to the chosen owner.

        Args:
            request (HttpRequest): The admin request.
            queryset (QuerySet[Any]): The list before filtering.

        Returns:
            QuerySet[Any]: The list after filtering; unchanged when no
                choice is made.
        """
        if self.value() == "curated":
            return queryset.filter(**{f"{self.owner_path}__isnull": True})
        if self.value() == "organisation":
            return queryset.filter(**{f"{self.owner_path}__isnull": False})
        return queryset


class QuestionOwnerFilter(OwnerFilter):
    """The owner filter for questions, which reach it through the pack.

    Attributes:
        owner_path (str): Through the question's pack.
    """

    owner_path = "pack__organisation"


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin[Category]):
    """Admin pages for categories.

    Attributes:
        list_display (tuple[str, ...]): The columns in the list.
        search_fields (tuple[str, ...]): What the search box matches.
        prepopulated_fields (dict[str, tuple[str, ...]]): The slug is
            filled in from the name as staff type it.
    """

    list_display = ("name", "slug")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}  # noqa: RUF012


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin[Tag]):
    """Admin pages for tags.

    Attributes:
        search_fields (tuple[str, ...]): What the search box matches;
            also needed for the tag picker on questions.
    """

    search_fields = ("name",)


@admin.register(Pack)
class PackAdmin(admin.ModelAdmin[Pack]):
    """Admin pages for packs, with question counts in the list.

    Attributes:
        list_display (tuple[str, ...]): The columns in the list.
        list_filter (tuple[Any, ...]): The filters in the sidebar.
        search_fields (tuple[str, ...]): What the search box matches;
            also needed for the pack picker on questions.
        list_select_related (tuple[str, ...]): Fetches each pack's
            organisation in the same query as the list.
        autocomplete_fields (tuple[str, ...]): Fields picked with a
            search box.
        readonly_fields (tuple[str, ...]): Fields shown but not
            editable.
    """

    list_display = ("title", "owner", "published_count", "question_count", "updated_at")
    list_filter = (OwnerFilter, "organisation")
    search_fields = ("title", "organisation__name")
    list_select_related = ("organisation",)
    autocomplete_fields = ("organisation",)
    readonly_fields = ("created_by", "created_at", "updated_at")

    def get_queryset(self, request: HttpRequest) -> QuerySet[Pack]:
        """Count each pack's questions in the same query as the list.

        Args:
            request (HttpRequest): The admin request.

        Returns:
            QuerySet[Pack]: The packs, each with `question_total` and
                `published_total` worked out by the database.
        """
        return (
            super()
            .get_queryset(request)
            .annotate(
                question_total=Count("questions"),
                published_total=Count(
                    "questions", filter=Q(questions__status=Question.Status.PUBLISHED)
                ),
            )
        )

    @admin.display(description="Owner", ordering="organisation__name")
    def owner(self, obj: Pack) -> str:
        """Show who owns the pack.

        Args:
            obj (Pack): The pack in this row.

        Returns:
            str: The organisation's name, or "Curated".
        """
        return obj.organisation.name if obj.organisation else "Curated"

    @admin.display(description="Questions", ordering="question_total")
    def question_count(self, obj: Pack) -> int:
        """Show how many questions the pack has, in any status.

        Args:
            obj (Pack): The pack in this row, annotated by
                `get_queryset`.

        Returns:
            int: The number of questions.
        """
        total: int = getattr(obj, "question_total", 0)
        return total

    @admin.display(description="Published", ordering="published_total")
    def published_count(self, obj: Pack) -> int:
        """Show how many of the pack's questions are published.

        Args:
            obj (Pack): The pack in this row, annotated by
                `get_queryset`.

        Returns:
            int: The number of published questions.
        """
        total: int = getattr(obj, "published_total", 0)
        return total

    def save_model(self, request: HttpRequest, obj: Pack, form: Any, change: bool) -> None:
        """Record who made a new pack, then save it.

        Args:
            request (HttpRequest): The admin request.
            obj (Pack): The pack being saved.
            form (Any): The pack's form.
            change (bool): False when the pack is new.
        """
        if not change:
            obj.created_by = request.user  # type: ignore[assignment]
        super().save_model(request, obj, form, change)


class OptionForm(forms.ModelForm[Option]):
    """One row of the options table."""

    def validate_constraints(self) -> None:
        """Leave the option's database constraints to the whole table.

        Django normally checks each row's constraints against the rows
        already saved. Every constraint on `Option` is about the whole
        question, though: the row's position is set when the question
        is saved, and moving the correct answer from one row to another
        would look like two correct answers to a row checked against
        the old ones. `OptionInlineFormSet.clean` checks the rows
        together instead, and the database still has the last word.
        """


class OptionInlineFormSet(BaseInlineFormSet[Option, Question, forms.ModelForm[Option]]):
    """The options table under a question, with checks across rows.

    A draft may be incomplete, so this doesn't insist on a correct
    option; `Question.problems()` does that before review. It does
    stop two options being ticked as correct, which the database would
    refuse with an error page instead of a message.
    """

    def clean(self) -> None:
        """Check that at most one kept option is marked correct.

        Raises:
            ValidationError: If more than one option is ticked.
        """
        super().clean()
        if self.instance.kind == Question.Kind.TRUE_FALSE:
            return
        kept = [
            form.cleaned_data
            for form in self.forms
            if form.cleaned_data and not form.cleaned_data.get("DELETE")
        ]
        if sum(bool(data.get("is_correct")) for data in kept) > 1:
            raise forms.ValidationError("Only one option can be correct.", code="two_correct")


class OptionInline(admin.TabularInline[Option, Question]):
    """The options of a multiple choice question, edited on its page.

    Positions aren't typed in: they follow the order of the rows, and
    are renumbered 1 to 4 when the question is saved.

    Attributes:
        model (type[Option]): The model shown in the table.
        form (type[OptionForm]): The form for each row.
        formset (type[OptionInlineFormSet]): Adds the checks across
            rows.
        fields (tuple[str, ...]): The columns shown.
        max_num (int): At most four options.
        validate_max (bool): Refuse a fifth option with a message.
    """

    model = Option
    form = OptionForm
    formset = OptionInlineFormSet
    fields = ("text", "is_correct")
    max_num = 4
    validate_max = True

    def get_extra(self, request: HttpRequest, obj: Question | None = None, **kwargs: Any) -> int:
        """Offer empty rows up to four options in all.

        Args:
            request (HttpRequest): The admin request.
            obj (Question | None): The question, or None on the add
                page.
            **kwargs (Any): Passed on by Django; unused.

        Returns:
            int: How many empty rows to show.
        """
        return 4 if obj is None else max(0, 4 - obj.options.count())

    def has_add_permission(self, request: HttpRequest, obj: Question | None = None) -> bool:
        """Allow adding options only while the question is a draft.

        Args:
            request (HttpRequest): The admin request.
            obj (Question | None): The question, or None on the add
                page.

        Returns:
            bool: True for a new question or a draft, if the user may
                change questions at all.
        """
        return _is_editable(obj) and super().has_add_permission(request, obj)

    def has_change_permission(self, request: HttpRequest, obj: Question | None = None) -> bool:
        """Allow changing options only while the question is a draft.

        Args:
            request (HttpRequest): The admin request.
            obj (Question | None): The question, or None.

        Returns:
            bool: True for a new question or a draft, if the user may
                change questions at all.
        """
        return _is_editable(obj) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request: HttpRequest, obj: Question | None = None) -> bool:
        """Allow deleting options only while the question is a draft.

        Args:
            request (HttpRequest): The admin request.
            obj (Question | None): The question, or None.

        Returns:
            bool: True for a new question or a draft, if the user may
                change questions at all.
        """
        return _is_editable(obj) and super().has_delete_permission(request, obj)


class QuestionAdminForm(forms.ModelForm[Question]):
    """The question form, plus the answer to a true or false question.

    True or false questions don't use the options table: their two
    options are written for the editor from this one choice.

    Attributes:
        true_false_answer (forms.ChoiceField): Which of True and
            False is correct; only for true or false questions.
    """

    true_false_answer = forms.ChoiceField(
        label="True or false answer",
        choices=[("", "---------"), ("True", "True"), ("False", "False")],
        required=False,
        help_text="For true or false questions only: the options are filled in for you.",
    )

    class Meta:
        """Binds the form to the question model.

        Attributes:
            model (type[Question]): The model the form edits.
            fields (tuple[str, ...]): The model fields staff may edit;
                the workflow fields change only through actions.
        """

        model = Question
        fields = ("pack", "kind", "prompt", "category", "tags", "source", "seconds")

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Show the answer an existing true or false question has.

        Args:
            *args (Any): Passed on to `ModelForm`.
            **kwargs (Any): Passed on to `ModelForm`.
        """
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.kind == Question.Kind.TRUE_FALSE:
            correct = self.instance.options.filter(is_correct=True).first()
            self.fields["true_false_answer"].initial = correct.text if correct else ""


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin[Question]):
    """Admin pages for writing, reviewing and publishing questions.

    Attributes:
        form (type[QuestionAdminForm]): Adds the true or false answer.
        inlines (tuple[type[OptionInline], ...]): The options table.
        fieldsets (Any): The sections on a question's page.
        list_display (tuple[str, ...]): The columns in the list.
        list_filter (tuple[Any, ...]): The filters in the sidebar.
        search_fields (tuple[str, ...]): What the search box matches.
        list_select_related (tuple[str, ...]): Fetches each question's
            pack, its organisation and the category with the list.
        autocomplete_fields (tuple[str, ...]): Fields picked with a
            search box.
        actions (tuple[str, ...]): The workflow actions on the list.
    """

    form = QuestionAdminForm
    inlines = (OptionInline,)
    fieldsets = (
        (None, {"fields": ("pack", "kind", "prompt", "true_false_answer")}),
        ("Sorting", {"fields": ("category", "tags", "source", "seconds")}),
        (
            "Workflow",
            {"fields": ("status", "published_at", "created_by", "updated_at", "external_id")},
        ),
    )
    list_display = ("__str__", "pack", "category", "kind", "source", "status", "is_ready")
    list_filter = ("status", "kind", "source", "category", QuestionOwnerFilter, "tags")
    search_fields = ("prompt", "options__text", "pack__title")
    list_select_related = ("pack__organisation", "category")
    autocomplete_fields = ("pack", "tags")
    actions = ("submit_for_review", "publish", "return_to_draft")

    def get_queryset(self, request: HttpRequest) -> QuerySet[Question]:
        """Fetch every listed question's options in one extra query.

        The "Ready" column calls `problems()`, which reads the options;
        this keeps that to one query for the whole page.

        Args:
            request (HttpRequest): The admin request.

        Returns:
            QuerySet[Question]: The questions, options prefetched.
        """
        return super().get_queryset(request).prefetch_related("options")

    def get_readonly_fields(
        self, request: HttpRequest, obj: Question | None = None
    ) -> tuple[str, ...]:
        """Lock a question while it is in review or published.

        Args:
            request (HttpRequest): The admin request.
            obj (Question | None): The question, or None on the add
                page.

        Returns:
            tuple[str, ...]: The workflow fields always; every field
                when the question isn't a draft.
        """
        workflow = ("status", "published_at", "created_by", "updated_at", "external_id")
        if _is_editable(obj):
            return workflow
        return (
            "pack",
            "kind",
            "prompt",
            "category",
            "tags",
            "source",
            "seconds",
            *workflow,
        )

    def get_fieldsets(self, request: HttpRequest, obj: Question | None = None) -> Any:
        """Leave out the true or false answer once a question is locked.

        It isn't a model field, so it can't be shown read-only.

        Args:
            request (HttpRequest): The admin request.
            obj (Question | None): The question, or None.

        Returns:
            Any: The sections on the page.
        """
        if _is_editable(obj):
            return self.fieldsets
        main = ("pack", "kind", "prompt")
        return ((None, {"fields": main}), *self.fieldsets[1:])

    @admin.display(description="Ready", boolean=True)
    def is_ready(self, obj: Question) -> bool:
        """Show whether the question could go for review as it is.

        Args:
            obj (Question): The question in this row.

        Returns:
            bool: True when `problems()` finds nothing.
        """
        return not obj.problems()

    def save_model(self, request: HttpRequest, obj: Question, form: Any, change: bool) -> None:
        """Record who wrote a new question, then save it.

        Args:
            request (HttpRequest): The admin request.
            obj (Question): The question being saved.
            form (Any): The question's form.
            change (bool): False when the question is new.
        """
        if not change:
            obj.created_by = request.user  # type: ignore[assignment]
        super().save_model(request, obj, form, change)

    def save_related(self, request: HttpRequest, form: Any, formsets: Any, change: bool) -> None:
        """Save tags and options, then fill in true or false options.

        Args:
            request (HttpRequest): The admin request.
            form (Any): The question's form.
            formsets (Any): The options formset.
            change (bool): False when the question is new.
        """
        super().save_related(request, form, formsets, change)
        question: Question = form.instance
        answer = form.cleaned_data.get("true_false_answer")
        if question.kind == Question.Kind.TRUE_FALSE and answer:
            question.options.all().delete()
            Option.objects.bulk_create(
                Option(question=question, position=index, text=text, is_correct=text == answer)
                for index, text in enumerate(TRUE_FALSE_TEXTS, start=1)
            )

    def save_formset(self, request: HttpRequest, form: Any, formset: Any, change: bool) -> None:
        """Save the options in an order the database accepts.

        Deleted rows go first. The rest are numbered 1 upwards in the
        order shown, then saved with the correct option last: there
        can be only one correct option at any moment (that index can't
        wait until the commit), so un-ticking the old answer must be
        saved before ticking the new one.

        Args:
            request (HttpRequest): The admin request.
            form (Any): The question's form.
            formset (Any): The options formset.
            change (bool): False when the question is new.
        """
        formset.save(commit=False)
        for option in formset.deleted_objects:
            option.delete()
        kept = [
            row.instance
            for row in formset.forms
            if row.cleaned_data
            and not row.cleaned_data.get("DELETE")
            and (row.instance.pk or row.has_changed())
        ]
        for position, option in enumerate(kept, start=1):
            option.question = form.instance
            option.position = position
        for option in sorted(kept, key=lambda option: option.is_correct):
            option.save()

    @admin.action(description="Submit selected questions for review")
    def submit_for_review(self, request: HttpRequest, queryset: QuerySet[Question]) -> None:
        """Send the selected drafts for review.

        Args:
            request (HttpRequest): The admin request.
            queryset (QuerySet[Question]): The selected questions.
        """
        self._move_each(request, queryset, "submit_for_review", "sent for review")

    @admin.action(description="Publish selected questions", permissions=["publish"])
    def publish(self, request: HttpRequest, queryset: QuerySet[Question]) -> None:
        """Publish the selected questions that are in review.

        Shown only to users with the "questions.publish_question"
        permission.

        Args:
            request (HttpRequest): The admin request.
            queryset (QuerySet[Question]): The selected questions.
        """
        self._move_each(request, queryset, "publish", "published")

    @admin.action(description="Return selected questions to draft")
    def return_to_draft(self, request: HttpRequest, queryset: QuerySet[Question]) -> None:
        """Send the selected questions back to draft for changes.

        Args:
            request (HttpRequest): The admin request.
            queryset (QuerySet[Question]): The selected questions.
        """
        self._move_each(request, queryset, "return_to_draft", "returned to draft")

    def has_publish_permission(self, request: HttpRequest) -> bool:
        """Say whether this user may use the Publish action.

        Args:
            request (HttpRequest): The admin request.

        Returns:
            bool: True if the user has "questions.publish_question".
        """
        return request.user.has_perm("questions.publish_question")

    def _move_each(
        self, request: HttpRequest, queryset: QuerySet[Question], method: str, done: str
    ) -> None:
        """Run one workflow step on each question and report the result.

        Questions that can't move are left as they are, and the
        message says why, so one bad question doesn't stop the rest.

        Args:
            request (HttpRequest): The admin request.
            queryset (QuerySet[Question]): The selected questions.
            method (str): The `Question` method to call.
            done (str): How to describe a successful move, for the
                message.
        """
        moved = 0
        refused: list[str] = []
        for question in queryset.prefetch_related("options"):
            try:
                getattr(question, method)()
            except forms.ValidationError as error:
                refused.append(
                    f"\N{LEFT DOUBLE QUOTATION MARK}{question}\N{RIGHT DOUBLE QUOTATION MARK}"
                    f" wasn't {done}: {' '.join(error.messages)}"
                )
            else:
                moved += 1
        if moved:
            noun = "question" if moved == 1 else "questions"
            self.message_user(request, f"{moved} {noun} {done}.", messages.SUCCESS)
        for reason in refused:
            self.message_user(request, reason, messages.WARNING)


def _is_editable(question: Question | None) -> bool:
    """Say whether a question's content may be edited.

    Args:
        question (Question | None): The question, or None for a new one.

    Returns:
        bool: True for a new question or a draft.
    """
    return question is None or question.status == Question.Status.DRAFT
