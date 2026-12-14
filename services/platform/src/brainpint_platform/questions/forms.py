"""Forms for hosts' own packs and questions."""

from typing import Any, ClassVar

from django import forms
from django.db import transaction

from brainpint_platform.questions.models import TRUE_FALSE_TEXTS, Option, Pack, Question

# A multiple choice question has up to four answers, as in the admin.
MAX_ANSWERS = 4


class PackForm(forms.ModelForm[Pack]):
    """A pack's title and description.

    The organisation, author and credit fields aren't on the form: the
    view sets the organisation from the signed-in host, and a host's
    pack has no outside source.
    """

    class Meta:
        """Binds the form to the pack model.

        Attributes:
            model (type[Pack]): The model the form edits.
            fields (tuple[str, ...]): The fields hosts may set.
            widgets (dict[str, forms.Widget]): A short text box for the
                description.
        """

        model = Pack
        fields = ("title", "description")
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "description": forms.Textarea(attrs={"rows": 2}),
        }


class QuestionForm(forms.ModelForm[Question]):
    """A question with its answers, on one page.

    The answers aren't model fields: a multiple choice question has up
    to four answer boxes and a choice of which is right, and a true or
    false question a choice of True or False. Saving replaces the
    question's options with what the form holds.

    The pack, source, author and status aren't on the form; the view
    sets them on the question it passes in.

    Attributes:
        correct (forms.TypedChoiceField): Which answer box (1 to 4)
            holds the right answer, for multiple choice.
        true_false_answer (forms.ChoiceField): "True" or "False", for a
            true or false question.
    """

    correct = forms.TypedChoiceField(
        choices=[(number, f"Answer {number} is right") for number in range(1, MAX_ANSWERS + 1)],
        coerce=int,
        required=False,
        widget=forms.RadioSelect,
    )
    true_false_answer = forms.ChoiceField(
        label="The statement is",
        choices=[(text, text) for text in TRUE_FALSE_TEXTS],
        required=False,
        widget=forms.RadioSelect,
    )

    class Meta:
        """Binds the form to the question model.

        Attributes:
            model (type[Question]): The model the form edits.
            fields (tuple[str, ...]): The model fields hosts may set.
            labels (dict[str, str]): Friendlier field labels.
            widgets (dict[str, forms.Widget]): Radio buttons for the
                kind, a short text box for the prompt, and a number box
                for the seconds.
        """

        model = Question
        fields = ("prompt", "kind", "category", "seconds")
        labels: ClassVar[dict[str, str]] = {"prompt": "Question", "kind": "Type"}
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "prompt": forms.Textarea(attrs={"rows": 2}),
            "kind": forms.RadioSelect(),
            "seconds": forms.NumberInput(attrs={"min": 10, "max": 120, "inputmode": "numeric"}),
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Add the answer boxes, filled in from the saved options.

        Args:
            *args (Any): Passed on to `ModelForm`.
            **kwargs (Any): Passed on to `ModelForm`.
        """
        super().__init__(*args, **kwargs)
        for number in range(1, MAX_ANSWERS + 1):
            self.fields[f"answer_{number}"] = forms.CharField(
                label=f"Answer {number}", max_length=200, required=False
            )
        if self.instance.pk and not self.is_bound:
            self._fill_answers()

    def _fill_answers(self) -> None:
        """Show the question's saved options in the answer fields."""
        options = list(self.instance.options.all())
        right = next((option for option in options if option.is_correct), None)
        if self.instance.kind == Question.Kind.TRUE_FALSE:
            self.initial["true_false_answer"] = right.text if right else ""
            return
        for number, option in enumerate(options, start=1):
            self.initial[f"answer_{number}"] = option.text
        if right:
            self.initial["correct"] = options.index(right) + 1

    def answer_rows(self) -> list[tuple[forms.BoundField, Any]]:
        """Pair each answer box with its "this one is right" button.

        Returns:
            list[tuple[forms.BoundField, Any]]: Each answer field and
                the matching radio button of `correct`.
        """
        return [
            (self[f"answer_{number}"], radio)
            for number, radio in enumerate(self["correct"], start=1)
        ]

    def clean(self) -> dict[str, Any]:
        """Check the right answer isn't an empty box.

        Whether a question is complete (enough answers, one marked
        right, and so on) is checked when it is published, so a
        draft may be unfinished.

        Returns:
            dict[str, Any]: The cleaned data.
        """
        cleaned = super().clean() or {}
        correct = cleaned.get("correct")
        if (
            cleaned.get("kind") == Question.Kind.MULTIPLE_CHOICE
            and correct
            and not cleaned.get(f"answer_{correct}")
        ):
            self.add_error("correct", "The answer marked as right is empty.")
        return cleaned

    def answers(self) -> list[tuple[str, bool]]:
        """List the options to save, from the cleaned form.

        Returns:
            list[tuple[str, bool]]: Each option's text and whether it
                is right, in order. True or false questions always have
                True then False; multiple choice ones have the filled-in
                boxes, with gaps closed up.
        """
        data = self.cleaned_data
        if data["kind"] == Question.Kind.TRUE_FALSE:
            return [(text, text == data["true_false_answer"]) for text in TRUE_FALSE_TEXTS]
        return [
            (data[f"answer_{number}"], number == data["correct"])
            for number in range(1, MAX_ANSWERS + 1)
            if data[f"answer_{number}"]
        ]

    @transaction.atomic
    def save(self, commit: bool = True) -> Question:
        """Save the question and replace its options, together.

        The old options are deleted before the new ones are added, so
        the "one correct option" and "position" rules never see two
        options at once.

        Args:
            commit (bool): Must be True; the options need the saved
                question.

        Returns:
            Question: The saved question.

        Raises:
            ValueError: If `commit` is False.
        """
        if not commit:
            raise ValueError("QuestionForm always saves; the options need the question.")
        question = super().save()
        question.options.all().delete()
        Option.objects.bulk_create(
            Option(question=question, text=text, position=position, is_correct=is_correct)
            for position, (text, is_correct) in enumerate(self.answers(), start=1)
        )
        return question
